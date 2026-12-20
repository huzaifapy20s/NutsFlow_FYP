from collections import defaultdict
from decimal import Decimal

from app.services.uom_service import COST_QUANTUM

from app.models import Item, MovementType, ReferenceType, StockMovement, db


class InventoryService:
    @staticmethod
    def calculate_new_average_cost(item: Item, purchased_quantity: Decimal, unit_cost: Decimal) -> Decimal:
        current_stock = item.stock_quantity
        current_cost = item.average_cost

        if current_stock <= 0:
            return unit_cost

        new_total_quantity = current_stock + purchased_quantity
        new_total_value = (current_stock * current_cost) + (purchased_quantity * unit_cost)
        return (new_total_value / new_total_quantity).quantize(COST_QUANTUM)

    @staticmethod
    def apply_purchase_stock(purchase, purchase_items: list, user_id: int) -> None:
        for purchase_item in purchase_items:
            item = purchase_item.item
            item.average_cost = InventoryService.calculate_new_average_cost(
                item=item,
                purchased_quantity=purchase_item.quantity,
                unit_cost=purchase_item.unit_cost,
            )
            item.stock_quantity += purchase_item.quantity

            movement = StockMovement(
                item_id=item.id,
                movement_type=MovementType.PURCHASE,
                reference_type=ReferenceType.PURCHASE,
                reference_id=purchase.id,
                quantity=purchase_item.quantity,
                unit_cost=purchase_item.unit_cost,
                note=f"Purchase stock in for purchase #{purchase.id}",
                created_by_id=user_id,
            )
            db.session.add(movement)

    @staticmethod
    def validate_sale_stock(sale_items: list) -> None:
        """Check stock against total quantity per product (a sale can list the same item on multiple lines)."""
        totals = defaultdict(lambda: Decimal("0.00"))
        item_by_id = {}
        for sale_item in sale_items:
            iid = sale_item.item_id
            totals[iid] += sale_item.quantity
            item_by_id[iid] = sale_item.item
        for iid, total_q in totals.items():
            item = item_by_id[iid]
            if item.stock_quantity < total_q:
                raise ValueError(
                    f"Insufficient stock for item '{item.item_name}'. "
                    f"Available: {item.stock_quantity}, Requested: {total_q}"
                )

    @staticmethod
    def apply_sale_stock(sale, sale_items: list, user_id: int) -> None:
        InventoryService.validate_sale_stock(sale_items)

        for sale_item in sale_items:
            item = sale_item.item
            remaining = item.stock_quantity - sale_item.quantity
            value = item.stock_quantity * item.average_cost - sale_item.quantity * sale_item.unit_cost_snapshot
            if value < Decimal("-0.005"):
                raise ValueError("Sale reversal/edit would create an invalid inventory valuation.")
            if remaining:
                item.average_cost = (max(value, Decimal("0")) / remaining).quantize(COST_QUANTUM)
            item.stock_quantity = remaining

            movement = StockMovement(
                item_id=item.id,
                movement_type=MovementType.SALE,
                reference_type=ReferenceType.SALE,
                reference_id=sale.id,
                quantity=sale_item.quantity,
                unit_cost=sale_item.unit_cost_snapshot,
                note=f"Sale stock out for sale #{sale.id}",
                created_by_id=user_id,
            )
            db.session.add(movement)

    @staticmethod
    def reverse_sale_stock(sale, sale_items: list, user_id: int) -> None:
        for sale_item in sale_items:
            item = sale_item.item
            item.average_cost = InventoryService.calculate_new_average_cost(
                item, sale_item.quantity, sale_item.unit_cost_snapshot)
            item.stock_quantity += sale_item.quantity

            movement = StockMovement(
                item_id=item.id,
                movement_type=MovementType.SALE_RETURN,
                reference_type=ReferenceType.SALE,
                reference_id=sale.id,
                quantity=sale_item.quantity,
                unit_cost=sale_item.unit_cost_snapshot,
                note=f"Bill correction/cancellation stock recovery for sale #{sale.id}",
                created_by_id=user_id,
            )
            db.session.add(movement)

    @staticmethod
    def reverse_purchase_stock(purchase, user_id: int) -> None:
        """Only reverse purchases without subsequent item activity.

        Rewriting a purchase already used by sales would rewrite historical WAC
        and COGS. Reject that operation instead of silently corrupting valuation.
        """
        original = StockMovement.query.filter_by(
            reference_type=ReferenceType.PURCHASE, reference_id=purchase.id,
            movement_type=MovementType.PURCHASE).all()
        if not original:
            raise ValueError("Cannot reverse purchase: original stock movement is missing; reconcile this historical purchase first.")
        expected = defaultdict(lambda: [Decimal("0"), Decimal("0")])
        for line in purchase.purchase_items:
            expected[line.item_id][0] += line.quantity
            expected[line.item_id][1] += line.quantity * line.unit_cost
        effective = defaultdict(lambda: [Decimal("0"), Decimal("0")])
        for movement in StockMovement.query.filter_by(reference_type=ReferenceType.PURCHASE, reference_id=purchase.id):
            if movement.unit_cost is None:
                raise ValueError("Original inventory cost is unavailable. Reconcile this legacy purchase first.")
            sign = -1 if movement.movement_type == MovementType.ADJUSTMENT_OUT else 1
            effective[movement.item_id][0] += sign * movement.quantity
            effective[movement.item_id][1] += sign * movement.quantity * movement.unit_cost
        if any(effective[key][0] != expected[key][0] or abs(effective[key][1] - expected[key][1]) > Decimal("0.005")
               for key in set(expected) | set(effective)):
            raise ValueError("Original stock movements do not match this purchase. Reconcile it before correction or cancellation.")
        for item_id in sorted({line.item_id for line in purchase.purchase_items}):
            count = sum(line.item_id == item_id for line in purchase.purchase_items)
            current = sorted((movement for movement in original if movement.item_id == item_id), key=lambda movement:movement.id, reverse=True)[:count]
            if (len(current) != count or sum((row.quantity for row in current), Decimal("0")) != expected[item_id][0]
                    or abs(sum((row.quantity * row.unit_cost for row in current), Decimal("0")) - expected[item_id][1]) > Decimal("0.005")):
                raise ValueError("The effective purchase stock posting is unavailable. Reconcile this purchase first.")
            # Corrections can add an SKU that already had stock. Only activity
            # after that SKU's current posting can depend on this contribution.
            first_id = min(row.id for row in current)
            later = StockMovement.query.filter(
                StockMovement.item_id == item_id, StockMovement.id > first_id,
                ~((StockMovement.reference_type == ReferenceType.PURCHASE) &
                  (StockMovement.reference_id == purchase.id))).all()
            # Fully reversed downstream transactions leave audit movements but
            # no quantity/value effect. They do not prevent a safe reversal.
            effects = defaultdict(lambda: [Decimal("0"), Decimal("0")])
            for movement in later:
                if movement.unit_cost is None:
                    raise ValueError("This purchase has subsequent stock activity and cannot be edited or cancelled safely.")
                sign = Decimal("-1") if movement.movement_type in (MovementType.SALE, MovementType.ADJUSTMENT_OUT) else Decimal("1")
                effect = effects[(movement.reference_type, movement.reference_id)]
                effect[0] += sign * movement.quantity
                effect[1] += sign * movement.quantity * (movement.unit_cost or Decimal("0"))
            if any(quantity != 0 or value != 0 for quantity, value in effects.values()):
                raise ValueError("This purchase has subsequent stock activity and cannot be edited or cancelled safely.")
        for line in purchase.purchase_items:
            item = line.item
            remaining = item.stock_quantity - line.quantity
            if remaining < 0:
                raise ValueError(f"Cannot reverse purchase: insufficient stock for {item.item_name}.")
            remaining_value = item.stock_quantity * item.average_cost - line.quantity * line.unit_cost
            if remaining_value < Decimal("-0.005"):
                raise ValueError("Cannot reverse purchase: inventory value would become negative.")
            item.stock_quantity = remaining
            item.average_cost = (max(remaining_value, Decimal("0")) / remaining).quantize(COST_QUANTUM) if remaining else Decimal("0")
            db.session.add(StockMovement(
                item=item, movement_type=MovementType.ADJUSTMENT_OUT,
                reference_type=ReferenceType.PURCHASE, reference_id=purchase.id,
                quantity=line.quantity, unit_cost=line.unit_cost,
                note=f"Purchase #{purchase.id} reversal", created_by_id=user_id))
