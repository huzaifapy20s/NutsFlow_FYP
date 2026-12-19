export function variantSearchText(item) {
  return [item.item_name, item.sku, item.category, item.parent_product_name, item.variety_name, item.grade_name,
    item.origin, item.size, item.processing, item.form, ...(item.sku_aliases || [])].filter(Boolean).join(" ").toLowerCase();
}
export function filterVariants(items, filters = {}, search = "") {
  const term = search.trim().toLowerCase();
  return items.filter(item => {
    for (const name of ["category_id", "parent_product_id", "variety_id", "grade_id"]) if (filters[name] && Number(item[name]) !== Number(filters[name])) return false;
    const available = item.is_sellable ?? item.is_active;
    if ((filters.status || "active") === "active" && !available) return false;
    if (filters.status === "inactive" && available) return false;
    const quantity = Number(item.stock_quantity);
    if (filters.stock_status === "out" && quantity > 0) return false;
    if (filters.stock_status === "available" && quantity <= 0) return false;
    if (filters.stock_status === "low" && quantity > Number(item.low_stock_threshold)) return false;
    return !term || variantSearchText(item).includes(term);
  });
}
