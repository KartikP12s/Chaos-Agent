"""Threadline clothing store: executable local checkout model (standard library only).
Contract: handle(event) returns a JSON-compatible receipt. No network or real payments.
"""
CATALOG = {"tee": {"price": 25, "stock": 20}, "hoodie": {"price": 65, "stock": 5}}

def handle(event):
    cart = event.get("cart", [{"sku": "tee", "quantity": 2}])
    total = 0
    for item in cart:
        product = CATALOG[item["sku"]]
        if item["quantity"] > product["stock"]:
            return {"status": "rejected", "reason": "Insufficient inventory"}
        total += product["price"] * item["quantity"]
    if event.get("database_unavailable"):
        raise ConnectionError("Order database unavailable")
    if event.get("payment_timeout"):
        raise TimeoutError("Payment response timed out; payment outcome is unknown")
    if event.get("requests_per_second", 10) > event.get("capacity", 100):
        return {"status": "overloaded", "reason": "Checkout capacity exceeded"}
    return {"status": "confirmed", "total": total, "currency": "USD", "items": cart}
