"""Immutable linked returns. Refunds require physical-settlement confirmation."""
from collections import defaultdict
from datetime import date, datetime, timezone
from decimal import Decimal
import hashlib
import json
from app.models import (db, ReturnDocument, Sale, Purchase, StockMovement, MovementType,
                        ReferenceType, FinancialAccount, PaymentStatus, JournalEntry)
from app.services.transaction_service import atomic_commerce, lock_items
from app.services.accounting_service import AccountingService
from app.services.inventory_service import InventoryService
from app.services.uom_service import decimal_value, factor, money, COST_QUANTUM, QUANTUM
from app.services.product_report_service import allocated_lines
from app.services.catalog_service import serialize_snapshot
from app.utils.validators import parse_int


class ReturnService:
    @staticmethod
    def invoice(kind, invoice_id, lock=False):
        if kind not in ("sales", "purchases"): raise ValueError("Unknown return type.")
        query = (Sale if kind == "sales" else Purchase).query.filter_by(id=invoice_id)
        invoice = query.with_for_update().populate_existing().first() if lock else query.first()
        if not invoice: raise LookupError("Original invoice not found.")
        return invoice

    @staticmethod
    def documents(kind, invoice_id):
        return ReturnDocument.query.filter_by(kind=kind, **{"sale_id" if kind == "sales" else "purchase_id":invoice_id})

    @staticmethod
    def guard(kind, invoice_id):
        if ReturnService.documents(kind, invoice_id).first():
            raise ValueError("This invoice has return history. Financial editing/cancellation is blocked; preserve the linked return documents.")

    @staticmethod
    def eligibility(kind, invoice):
        lines = invoice.sale_items if kind == "sales" else invoice.purchase_items
        returned = defaultdict(lambda:[Decimal("0"),Decimal("0"),Decimal("0")])
        for document in ReturnService.documents(kind, invoice.id).filter_by(status="completed"):
            for line in document.lines:
                for index,key in enumerate(("quantity","amount","historical_cost")):
                    returned[line["line_id"]][index] += Decimal(line.get(key,"0"))
        result=[]
        for line, allocation in allocated_lines(invoice, list(lines)):
            prior=returned[line.id]
            result.append(dict(**serialize_snapshot(line),line_id=line.id,item_id=line.item_id,
                quantity=str(line.quantity),returned=str(prior[0]),remaining=str(line.quantity-prior[0]),
                available_stock=str(line.item.stock_quantity),base_unit=line.base_unit,selected_unit=line.selected_unit,
                pricing_unit=line.pricing_unit,rate=str(line.unit_price if kind=="sales" else line.purchase_rate),
                allocation=str(allocation),returned_amount=str(prior[1]),returned_cost=str(prior[2]),
                historical_unit_cost=str(line.unit_cost_snapshot if kind=="sales" else line.unit_cost)))
        return result

    @staticmethod
    def status(kind, invoice):
        rows=ReturnService.eligibility(kind,invoice)
        if not any(Decimal(row["returned"]) for row in rows):return "completed"
        return "fully_returned" if all(Decimal(row["remaining"])==0 for row in rows) else "partially_returned"

    @staticmethod
    def serialize(document):
        return dict(id=document.id,reference=document.reference,kind=document.kind,status=document.status,revision=document.revision,
            reason=document.reason,settlement=document.settlement,amount=str(document.amount),due_applied=str(document.due_applied),
            refund=str(document.refund),account_id=document.account_id,created_at=document.created_at.isoformat(),
            lines=document.lines,audit=document.audit,journal_id=document.journal_id,reversal_id=document.reversal_id)

    @staticmethod
    def move(invoice, kind, item, quantity, cost, movement_type, user_id):
        outgoing=movement_type in (MovementType.ADJUSTMENT_OUT,MovementType.SALE)
        if outgoing:
            remaining=item.stock_quantity-quantity
            value=item.stock_quantity*item.average_cost-quantity*cost
            if remaining<0 or value<Decimal("-0.005"):raise ValueError("Insufficient returnable stock or inventory value.")
            item.average_cost=(max(value,Decimal("0"))/remaining).quantize(COST_QUANTUM) if remaining else Decimal("0")
            item.stock_quantity=remaining
        else:
            item.average_cost=InventoryService.calculate_new_average_cost(item,quantity,cost)
            item.stock_quantity+=quantity
        movement=StockMovement(item_id=item.id,reference_type=ReferenceType.SALE if kind=="sales" else ReferenceType.PURCHASE,
            reference_id=invoice.id,quantity=quantity,unit_cost=cost,movement_type=movement_type,
            note="Linked return document stock adjustment",created_by_id=user_id)
        db.session.add(movement);db.session.flush()
        return movement.id

    @staticmethod
    @atomic_commerce
    def create(kind, invoice_id, payload, user_id):
        invoice=ReturnService.invoice(kind,invoice_id,True)
        key=payload.get("request_key")
        if not isinstance(key,str) or not key or len(key)>80:raise ValueError("A valid request key is required.")
        fingerprint=hashlib.sha256(json.dumps([kind,invoice_id,payload],sort_keys=True,default=str).encode()).hexdigest()
        existing=ReturnDocument.query.filter_by(request_key=key).first()
        if existing:
            if existing.fingerprint!=fingerprint or existing.user_id!=user_id:raise ValueError("Request key already used for a different return.")
            return ReturnService.serialize(existing)
        if getattr(invoice,"sale_status" if kind=="sales" else "purchase_status")!="completed":raise ValueError("Only completed invoices can have returns.")
        reason=payload.get("reason")
        if not isinstance(reason,str) or not reason.strip():raise ValueError("Enter a return reason.")
        rows=payload.get("lines")
        if not isinstance(rows,list) or not rows:raise ValueError("Select return items and quantities.")
        originals=invoice.sale_items if kind=="sales" else invoice.purchase_items
        locked=lock_items([line.item_id for line in originals])
        eligible={row["line_id"]:row for row in ReturnService.eligibility(kind,invoice)}
        selected=[];seen=set();projected={id_:item.stock_quantity for id_,item in locked.items()}
        for row in rows:
            line_id=parse_int(row.get("line_id"),"Invoice item")
            if line_id in seen or line_id not in eligible:raise ValueError("Invalid or duplicate invoice item.")
            seen.add(line_id);source=eligible[line_id];item=locked[source["item_id"]]
            q=decimal_value(row.get("quantity"),"Return quantity")*factor(row.get("unit") or source["selected_unit"],source["base_unit"])
            if q!=q.quantize(QUANTUM) or q>Decimal(source["remaining"]):raise ValueError("Return quantity exceeds the remaining eligible quantity or precision.")
            total=Decimal(source["returned"])+q
            amount=money(Decimal(source["allocation"])*total/Decimal(source["quantity"]))-Decimal(source["returned_amount"])
            historical=money(Decimal(source["historical_unit_cost"])*total)-Decimal(source["returned_cost"])
            condition=row.get("condition") if kind=="sales" else "sellable"
            if kind=="sales" and (condition not in ("sellable","damaged") or payload.get("goods_received") is not True):raise ValueError("Confirm goods actually received and select their condition.")
            cost=Decimal(source["historical_unit_cost"]) if kind=="sales" else item.average_cost
            if kind=="purchases" and projected[item.id]<q:raise ValueError("Return quantity exceeds available stock.")
            carrying=money(projected[item.id]*cost)-money((projected[item.id]-q)*cost) if kind=="purchases" else money(q*cost)
            if kind=="purchases":projected[item.id]-=q
            selected.append({**source,"quantity":str(q),"amount":str(amount),"historical_cost":str(historical),
                "condition":condition,"stock_cost":str(cost),"carrying_value":str(carrying)})
        amount=money(sum((Decimal(row["amount"]) for row in selected),Decimal("0")))
        if amount<0:raise ValueError("Invalid return amount.")
        settlement=payload.get("settlement")
        if settlement=="pending":raise ValueError("Pending customer/supplier credits require a dedicated credit settlement workflow, which is not configured. No cash entry has been posted.")
        if settlement not in ("outstanding","cash","bank"):raise ValueError("Choose an available settlement method.")
        due=min(invoice.balance_due,amount);refund=amount-due
        if settlement=="outstanding" and refund:raise ValueError("Return exceeds invoice outstanding balance. Choose an actual cash/bank settlement; pending credit is unavailable.")
        account=None
        if refund:
            if payload.get("settled") is not True:raise ValueError("Confirm the refund was actually paid/received.")
            account=FinancialAccount.query.filter_by(id=parse_int(payload.get("account_id"),"Refund account"),is_active=True).with_for_update().first()
            if not account or account.account_type!=settlement:raise ValueError("Select a matching active cash/bank account.")
            if not account.chart_account.is_active or account.chart_account.account_type!="asset":raise ValueError("Refund account must link to an active asset account.")
            if kind=="sales" and account.current_balance<refund:raise ValueError("Insufficient refund account balance.")
        codes={name:AccountingService.get_chart_account_by_code(code).id for name,code in
            (("inventory","1200"),("cogs","5000"),("revenue","4000"),("party","1100" if kind=="sales" else "2000"))}
        lines=[]
        def posting(account_id, net):
            if net:lines.append(dict(account_id=account_id,debit_amount=max(net,Decimal("0")),credit_amount=max(-net,Decimal("0"))))
        sign=1 if kind=="sales" else -1
        posting(codes["party"],-sign*due)
        if account:posting(account.chart_account_id,-sign*refund)
        movements=[]
        for row in selected:
            item=locked[row["item_id"]];q=Decimal(row["quantity"]);cost=Decimal(row["stock_cost"])
            if kind=="sales":
                posting(codes["revenue"],Decimal(row["amount"]))
                posting(codes["inventory"],Decimal(row["historical_cost"]))
                posting(codes["cogs"],-Decimal(row["historical_cost"]))
                movements.append(ReturnService.move(invoice,kind,item,q,cost,MovementType.SALE_RETURN,user_id))
                if row["condition"]=="damaged":
                    posting(codes["inventory"],-Decimal(row["historical_cost"]))
                    posting(codes["cogs"],Decimal(row["historical_cost"]))
                    movements.append(ReturnService.move(invoice,kind,item,q,cost,MovementType.ADJUSTMENT_OUT,user_id))
            else:
                carrying=Decimal(row["carrying_value"])
                posting(codes["inventory"],-carrying)
                posting(codes["cogs"],carrying-Decimal(row["amount"]))
                movements.append(ReturnService.move(invoice,kind,item,q,cost,MovementType.ADJUSTMENT_OUT,user_id))
        party=invoice.customer if kind=="sales" else invoice.supplier
        if due and not party:raise ValueError("Original invoice party is missing.")
        if party:party.current_balance-=due
        before_due=invoice.balance_due;invoice.balance_due-=due
        invoice.payment_status=PaymentStatus.PAID if not invoice.balance_due else PaymentStatus.PARTIAL if invoice.paid_amount else PaymentStatus.UNPAID
        if account:AccountingService.apply_financial_account_delta(account,-sign*refund,label=f"{kind} return refund")
        journal=AccountingService.create_journal_entry(entry_date=date.today(),reference_type=ReferenceType.SALE if kind=="sales" else ReferenceType.PURCHASE,
            reference_id=invoice.id,description=f"{kind.title()} return for {invoice.invoice_number}",created_by_id=user_id,lines=lines)
        document=ReturnDocument(kind=kind,reference="pending",request_key=key,fingerprint=fingerprint,reason=reason.strip(),
            settlement=settlement,amount=amount,due_applied=due,refund=refund,account_id=account.id if account else None,user_id=user_id,
            journal_id=journal.id,lines=selected,snapshot=dict(invoice_reference=invoice.invoice_number,before_due=str(before_due),after_due=str(invoice.balance_due),
                party_id=party.id if party else None,movement_ids=movements),audit=[] ,**{"sale_id" if kind=="sales" else "purchase_id":invoice.id})
        db.session.add(document);db.session.flush()
        document.reference=f"{'SRET' if kind=='sales' else 'PRET'}-{date.today():%y}-{document.id:06d}"
        journal.description=f"Return {document.reference} for {invoice.invoice_number}"
        document.audit=[dict(action="created",user_id=user_id,at=datetime.now(timezone.utc).isoformat(),reason=reason,journal_id=journal.id,movement_ids=movements)]
        db.session.commit();return ReturnService.serialize(document)

    @staticmethod
    @atomic_commerce
    def cancel(document_id,payload,user_id):
        document=ReturnDocument.query.filter_by(id=document_id).with_for_update().populate_existing().first()
        if not document:raise LookupError("Return not found.")
        if document.status!="completed" or payload.get("expected_revision")!=document.revision:raise ValueError("Return changed or already cancelled. Reload it.")
        if not isinstance(payload.get("reason"),str) or not payload["reason"].strip():raise ValueError("Enter a cancellation reason.")
        if payload.get("correction_confirmed") is not True or (document.refund and payload.get("settled") is not True):raise ValueError("Resolve the goods and payment settlement before cancelling this return.")
        invoice=ReturnService.invoice(document.kind,document.sale_id or document.purchase_id,True)
        if invoice.balance_due!=Decimal(document.snapshot["after_due"]):raise ValueError("Later settlements exist. Reconcile them before cancelling this return.")
        locked=lock_items([row["item_id"] for row in document.lines])
        originals=[db.session.get(StockMovement,id_) for id_ in document.snapshot["movement_ids"]]
        for item_id in locked:
            last=max(row.id for row in originals if row.item_id==item_id)
            later=StockMovement.query.filter(StockMovement.item_id==item_id,StockMovement.id>last).all()
            quantity=sum(((-1 if row.movement_type in (MovementType.SALE,MovementType.ADJUSTMENT_OUT) else 1)*row.quantity for row in later),Decimal("0"))
            value=sum(((-1 if row.movement_type in (MovementType.SALE,MovementType.ADJUSTMENT_OUT) else 1)*row.quantity*(row.unit_cost or 0) for row in later),Decimal("0"))
            if quantity or value or any(row.unit_cost is None for row in later):raise ValueError("Later stock activity exists. Reconcile it before cancelling this return.")
        account=db.session.get(FinancialAccount,document.account_id) if document.account_id else None
        if account and document.kind=="purchases" and account.current_balance<document.refund:raise ValueError("Insufficient balance to reverse the recorded refund.")
        movements=[]
        for row in reversed(originals):
            opposite=MovementType.ADJUSTMENT_IN if row.movement_type==MovementType.ADJUSTMENT_OUT else MovementType.ADJUSTMENT_OUT
            movements.append(ReturnService.move(invoice,document.kind,locked[row.item_id],row.quantity,row.unit_cost,opposite,user_id))
        entry=db.session.get(JournalEntry,document.journal_id)
        AccountingService.ensure_period_open(entry.entry_date)
        reversal=AccountingService.create_journal_entry(entry_date=date.today(),reference_type=entry.reference_type,reference_id=entry.reference_id,
            reversed_entry_id=entry.id,operation_type="reversal",
            description=f"Cancellation of return {document.reference}; journal #{entry.id}",created_by_id=user_id,
            lines=[dict(account_id=line.account_id,debit_amount=line.credit_amount,credit_amount=line.debit_amount) for line in entry.lines])
        party=invoice.customer if document.kind=="sales" else invoice.supplier
        if party:party.current_balance+=document.due_applied
        invoice.balance_due+=document.due_applied
        invoice.payment_status=PaymentStatus.PAID if not invoice.balance_due else PaymentStatus.PARTIAL if invoice.paid_amount else PaymentStatus.UNPAID
        if account:AccountingService.apply_financial_account_delta(account,(1 if document.kind=="sales" else -1)*document.refund,label="return cancellation refund")
        document.status="cancelled";document.revision+=1;document.reversal_id=reversal.id
        document.audit=[*document.audit,dict(action="cancelled",user_id=user_id,at=datetime.now(timezone.utc).isoformat(),reason=payload["reason"],reversal_id=reversal.id,movement_ids=movements)]
        db.session.commit();return ReturnService.serialize(document)


def party_return_effects(kind, party_id):
    result=[]
    for document in ReturnDocument.query.filter_by(kind=kind):
        if document.snapshot.get("party_id")!=party_id:continue
        for sign,journal_id in ((-1,document.journal_id),(1,document.reversal_id)):
            if journal_id and document.due_applied:
                journal=db.session.get(JournalEntry,journal_id)
                result.append((document.sale_id or document.purchase_id,datetime.combine(journal.entry_date,datetime.min.time()),
                    sign*document.due_applied,f"Return {document.reference}"))
    return result
