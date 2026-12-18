"""Small synthetic, PII-free fixtures. No .env, no database, no network."""
import sys
from pathlib import Path

import pandas as pd
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))


def _df(rows, cols):
    return pd.DataFrame(rows, columns=cols, dtype=str)


@pytest.fixture
def raw():
    customers = _df([
        ["1", "Test Person", "t@example.org", "+911234567890", "1 Street", "Pune", "411001", "2023-05-13", "Premium", "3", "100.50"],
        ["2", "Other Person", "o@example.org", "+910987654321", "2 Street", "Delhi", "110001", "2023-06-01", "new", "0", "0"],
        ["2", "Dup Person", "d@example.org", "+910000000000", "3 Street", "Delhi", "110001", "2023-06-02", "New", "1", "5"],
    ], ["customer_id", "customer_name", "email", "phone", "address", "area", "pincode", "registration_date", "customer_segment", "total_orders", "avg_order_value"])
    products = _df([
        ["10", "Onions", "Fruits & Vegetables", "A", "100", "120", "25", "3", "10", "50"],
        ["11", "Milk", "Dairy", "B", "50", "40", "10", "5", "20", "10"],
    ], ["product_id", "product_name", "category", "brand", "price", "mrp", "margin_percentage", "shelf_life_days", "min_stock_level", "max_stock_level"])
    orders = _df([
        ["100", "1", "2024-01-01 10:00:00", "2024-01-01 10:20:00", "2024-01-01 10:15:00", "On Time", "300.00", "Cash", "7", "9"],
        ["101", "2", "2024-01-01 11:00:00", "2024-01-01 11:20:00", "2024-01-01 11:40:00", "Slightly Delayed", "50.00", "UPI", "7", "9"],
        ["102", "999", "2024-01-02 12:00:00", "2024-01-02 12:20:00", "2024-01-02 12:30:00", "On Time", "10.00", "Card", "7", "9"],
        ["103", "1", "2024-01-03 12:00:00", "2024-01-03 11:00:00", "2024-01-03 12:30:00", "On Time", "10.00", "Card", "7", "9"],
        ["104", "1", "2024-01-04 12:00:00", "2024-01-04 12:20:00", "2024-01-04 12:30:00", "On Time", "-5", "Card", "7", "9"],
    ], ["order_id", "customer_id", "order_date", "promised_delivery_time", "actual_delivery_time", "delivery_status", "order_total", "payment_method", "delivery_partner_id", "store_id"])
    items = _df([
        ["100", "10", "3", "100.00"],
        ["101", "11", "1", "50.00"],
        ["100", "99", "1", "5.00"],
        ["101", "10", "0", "5.00"],
    ], ["order_id", "product_id", "quantity", "unit_price"])
    delivery = _df([
        ["100", "7", "2024-01-01 10:20:00", "2024-01-01 10:15:00", "-5.0", "1.2", "On Time", ""],
        ["101", "7", "2024-01-01 11:20:00", "2024-01-01 11:40:00", "20.0", "2.0", "Slightly Delayed", "Traffic"],
    ], ["order_id", "delivery_partner_id", "promised_time", "actual_time", "delivery_time_minutes", "distance_km", "delivery_status", "reasons_if_delayed"])
    feedback = _df([
        ["1", "100", "1", "4", "Call me on +91 98765 43210 or mail a.b@example.com", "Delivery", "Positive", "2024-01-02"],
        ["2", "101", "2", "9", "ok", "Delivery", "Neutral", "2024-01-02"],
        ["3", "101", "1", "3", "wrong owner", "Delivery", "Neutral", "2024-01-02"],
    ], ["feedback_id", "order_id", "customer_id", "rating", "feedback_text", "feedback_category", "sentiment", "feedback_date"])
    inv = _df([
        ["10", "17-03-2023", "4", "2"],
        ["10", "18-03-2023", "1", "3"],
        ["10", "18-03-2023", "1", "3"],
        ["11", "19-03-2023", "-1", "0"],
    ], ["product_id", "date", "stock_received", "damaged_stock"])
    alt = _df([
        ["10", "Mar-23", "4", "1"],
        ["10", "Mar-23", "5", "1"],
    ], ["product_id", "date", "stock_received", "damaged_stock"])
    mkt = _df([
        ["1", "Promo", "2024-01-01", "Premium", "App", "1000", "100", "10", "200", "800", "4.0"],
        ["2", "Promo", "2024-01-01", "All", "SMS", "100", "200", "10", "200", "800", "4.0"],
    ], ["campaign_id", "campaign_name", "date", "target_audience", "channel", "impressions", "clicks", "conversions", "spend", "revenue_generated", "roas"])
    return {"customers": customers, "products": products, "orders": orders, "order_items": items,
            "delivery_performance": delivery, "customer_feedback": feedback, "inventory_daily": inv,
            "inventory_alternate": alt, "marketing_performance": mkt}


@pytest.fixture
def cleaned(raw):
    from analytics.cleaning import clean_all
    return clean_all(raw)
