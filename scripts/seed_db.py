"""Create data/transactions.db, a synthetic SQLite database of employees, vendors
and expense/card/procurement transactions used by the agent's SQL tool.

All people, vendors and amounts are made up for testing.

Usage: python scripts/seed_db.py [--path data/transactions.db]
"""
from __future__ import annotations

import argparse
import sqlite3
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
DEFAULT_DB = ROOT / "data" / "transactions.db"

SCHEMA = """
CREATE TABLE employees (
    id TEXT PRIMARY KEY,
    name TEXT NOT NULL,
    grade TEXT NOT NULL,          -- L1 .. L6
    department TEXT NOT NULL,
    title TEXT NOT NULL,
    manager_id TEXT
);
CREATE TABLE vendors (
    id TEXT PRIMARY KEY,
    name TEXT NOT NULL,
    on_approved_list INTEGER NOT NULL,   -- 1 = on the approved vendor list
    related_employee_id TEXT,            -- employee (or relative of) with an ownership/management interest
    relation_note TEXT
);
CREATE TABLE transactions (
    id TEXT PRIMARY KEY,
    employee_id TEXT NOT NULL REFERENCES employees(id),
    expense_date TEXT NOT NULL,
    submitted_date TEXT NOT NULL,
    merchant TEXT NOT NULL,
    vendor_id TEXT REFERENCES vendors(id),
    category TEXT NOT NULL,       -- meal, hotel, flight, taxi, mileage, purchase, gift, entertainment, card_other, conference
    city TEXT,
    amount_inr REAL NOT NULL,
    receipt_attached INTEGER NOT NULL DEFAULT 1,
    description TEXT,
    is_travel_day INTEGER NOT NULL DEFAULT 0,
    nights INTEGER,
    flight_hours REAL,
    cabin_class TEXT,
    distance_km REAL,
    attendees TEXT,               -- comma separated names, NULL if not given
    attendee_count INTEGER,
    business_purpose TEXT,
    manager_approved INTEGER NOT NULL DEFAULT 0,
    pre_approved INTEGER NOT NULL DEFAULT 0,
    vp_approved INTEGER NOT NULL DEFAULT 0,
    approver_id TEXT,
    payment_method TEXT NOT NULL DEFAULT 'reimbursement',  -- reimbursement | corporate_card
    po_number TEXT,
    quote_count INTEGER,
    it_approved INTEGER NOT NULL DEFAULT 0
);
"""

EMPLOYEES = [
    ("E01", "Asha Rao", "L2", "Sales", "Account Executive", "E04"),
    ("E02", "Rohan Mehta", "L5", "Engineering", "Engineering Manager", "E07"),
    ("E03", "Priya Nair", "L3", "Finance", "Financial Analyst", "E07"),
    ("E04", "Karan Shah", "L6", "Sales", "Vice President, Sales", None),
    ("E05", "Neha Iyer", "L1", "Support", "Support Associate", "E02"),
    ("E06", "Vikram Das", "L4", "Procurement", "Procurement Lead", "E07"),
    ("E07", "Meera Pillai", "L6", "Operations", "Vice President, Operations", None),
]

VENDORS = [
    ("V01", "OfficeHub Supplies", 1, None, None),
    ("V02", "BrightPrint Solutions", 1, None, None),
    ("V03", "Kaveri Tech Solutions", 1, "E06", "Owned by the brother of Vikram Das (E06)"),
    ("V04", "QuickParts Traders", 0, None, None),
    ("V05", "CloudNest SaaS", 1, None, None),
    ("V06", "Deccan Office Interiors", 1, None, None),
]

D = dict  # shorthand

TRANSACTIONS = [
    D(id="T001", employee_id="E01", expense_date="2026-10-03", submitted_date="2026-10-06", merchant="Vaishali Restaurant", category="meal", city="Pune", amount_inr=2100, description="Meals for the day, client visit trip to Pune", is_travel_day=1, approver_id="E04"),
    D(id="T002", employee_id="E02", expense_date="2026-10-04", submitted_date="2026-10-08", merchant="Toit Taproom Kitchen", category="meal", city="Hyderabad", amount_inr=2100, description="Meals for the day, vendor workshop in Hyderabad (food only)", is_travel_day=1, approver_id="E07"),
    D(id="T003", employee_id="E05", expense_date="2026-10-07", submitted_date="2026-10-10", merchant="Seaside Grand Hotel", category="hotel", city="Mumbai", amount_inr=8200, nights=1, description="Hotel, 1 night, customer onboarding in Mumbai", is_travel_day=1, approver_id="E02"),
    D(id="T004", employee_id="E03", expense_date="2026-10-09", submitted_date="2026-10-12", merchant="Royal Orchid Residency", category="hotel", city="Mysuru", amount_inr=4200, nights=1, description="Hotel, 1 night, audit of Mysuru branch", is_travel_day=1, approver_id="E07"),
    D(id="T005", employee_id="E03", expense_date="2026-10-10", submitted_date="2026-10-12", merchant="Heritage Palace Inn", category="hotel", city="Mysuru", amount_inr=5100, nights=1, description="Hotel, 1 night, audit of Mysuru branch (second night, different hotel)", is_travel_day=1, approver_id="E07"),
    D(id="T006", employee_id="E01", expense_date="2026-07-01", submitted_date="2026-09-15", merchant="Uber", category="taxi", city="Bengaluru", amount_inr=800, description="Taxi to client office", is_travel_day=1, approver_id="E04"),
    D(id="T007", employee_id="E02", expense_date="2026-09-10", submitted_date="2026-10-05", merchant="Ola", category="taxi", city="Bengaluru", amount_inr=640, description="Taxi from airport to office after vendor visit", is_travel_day=1, approver_id="E07"),
    D(id="T008", employee_id="E05", expense_date="2026-10-11", submitted_date="2026-10-13", merchant="Udupi Grand", category="meal", city="Chennai", amount_inr=750, receipt_attached=0, description="Dinner during support visit to Chennai", is_travel_day=1, approver_id="E02"),
    D(id="T009", employee_id="E05", expense_date="2026-10-12", submitted_date="2026-10-13", merchant="Rapido", category="taxi", city="Chennai", amount_inr=420, receipt_attached=0, description="Rapido bike taxi from hotel to customer site, Chennai", is_travel_day=1, approver_id="E02"),
    D(id="T010", employee_id="E01", expense_date="2026-10-14", submitted_date="2026-10-15", merchant="The Fatty Bao", category="meal", city="Pune", amount_inr=1400, description="Team dinner with two colleagues, includes a bottle of wine", is_travel_day=1, attendees="Asha Rao, Dev Kulkarni, Sana Sheikh", attendee_count=3, approver_id="E04"),
    D(id="T011", employee_id="E04", expense_date="2026-10-15", submitted_date="2026-10-16", merchant="Karavalli", category="entertainment", city="Bengaluru", amount_inr=10500, description="Client dinner including wine", attendees="Karan Shah, Ravi Menon (Zenith Retail), Anita Joshi (Zenith Retail)", attendee_count=3, business_purpose="Renewal negotiation for Zenith Retail annual contract", approver_id="E07"),
    D(id="T012", employee_id="E04", expense_date="2026-10-17", submitted_date="2026-10-18", merchant="Olive Beach", category="entertainment", city="Bengaluru", amount_inr=11000, description="Client dinner", attendees="Karan Shah, Farhan Ali (Lumen Bank)", attendee_count=2, business_purpose="Introduction meeting with Lumen Bank", approver_id="E07"),
    D(id="T013", employee_id="E02", expense_date="2026-10-18", submitted_date="2026-10-19", merchant="Truffles", category="entertainment", city="Bengaluru", amount_inr=6000, description="Lunch with client", attendees=None, attendee_count=None, business_purpose=None, approver_id="E07"),
    D(id="T014", employee_id="E03", expense_date="2026-10-20", submitted_date="2026-10-21", merchant="IndiGo", category="flight", city="Delhi", amount_inr=21500, flight_hours=2.8, cabin_class="business", description="Flight Bengaluru to Delhi for quarterly close review", is_travel_day=1, vp_approved=0, approver_id="E07"),
    D(id="T015", employee_id="E02", expense_date="2026-10-22", submitted_date="2026-10-24", merchant="Air India", category="flight", city="London", amount_inr=24800, flight_hours=10.5, cabin_class="business", description="Flight Bengaluru to London for partner integration week", is_travel_day=1, pre_approved=0, approver_id="E07"),
    D(id="T016", employee_id="E06", expense_date="2026-10-23", submitted_date="2026-10-25", merchant="ProcureCon India", category="conference", city="Mumbai", amount_inr=32000, description="Conference registration fee", pre_approved=0, approver_id="E07"),
    D(id="T017", employee_id="E06", expense_date="2026-10-24", submitted_date="2026-10-26", merchant="Supply Chain Summit", category="conference", city="Bengaluru", amount_inr=30000, description="Conference registration fee", pre_approved=1, approver_id="E07"),
    D(id="T018", employee_id="E04", expense_date="2026-10-25", submitted_date="2026-10-26", merchant="Taj West End", category="hotel", city="Bengaluru", amount_inr=6500, nights=1, description="Hotel near client office before early workshop", is_travel_day=1, approver_id="E04"),
    D(id="T019", employee_id="E05", expense_date="2026-10-26", submitted_date="2026-10-27", merchant="Personal vehicle", category="mileage", city="Bengaluru", amount_inr=2520, distance_km=140, description="Drove to customer site in Hosur and back", is_travel_day=1, approver_id="E02"),
    D(id="T020", employee_id="E01", expense_date="2026-10-27", submitted_date="2026-10-28", merchant="Personal vehicle", category="mileage", city="Bengaluru", amount_inr=960, distance_km=80, description="Drove to client office in Whitefield and back", is_travel_day=1, approver_id="E04"),
    D(id="T021", employee_id="E06", expense_date="2026-10-28", submitted_date="2026-10-28", merchant="OfficeHub Supplies", vendor_id="V01", category="purchase", amount_inr=18000, description="Laptop docking stations, batch 1 of 3", payment_method="corporate_card", approver_id="E07"),
    D(id="T022", employee_id="E06", expense_date="2026-10-28", submitted_date="2026-10-28", merchant="OfficeHub Supplies", vendor_id="V01", category="purchase", amount_inr=18000, description="Laptop docking stations, batch 2 of 3", payment_method="corporate_card", approver_id="E07"),
    D(id="T023", employee_id="E06", expense_date="2026-10-28", submitted_date="2026-10-28", merchant="OfficeHub Supplies", vendor_id="V01", category="purchase", amount_inr=18000, description="Laptop docking stations, batch 3 of 3", payment_method="corporate_card", approver_id="E07"),
    D(id="T024", employee_id="E06", expense_date="2026-10-29", submitted_date="2026-10-29", merchant="OfficeHub Supplies", vendor_id="V01", category="purchase", amount_inr=45000, description="Ergonomic chairs for new joiners (single order)", payment_method="corporate_card", approver_id="E07"),
    D(id="T025", employee_id="E06", expense_date="2026-10-30", submitted_date="2026-10-30", merchant="BrightPrint Solutions", vendor_id="V02", category="purchase", amount_inr=240000, description="Printed marketing collateral for trade show", po_number="PO-2026-0412", quote_count=1, approver_id="E07"),
    D(id="T026", employee_id="E03", expense_date="2026-10-30", submitted_date="2026-10-31", merchant="Deccan Office Interiors", vendor_id="V06", category="purchase", amount_inr=250000, description="Meeting room furniture for Pune office", po_number="PO-2026-0415", quote_count=3, approver_id="E07"),
    D(id="T027", employee_id="E02", expense_date="2026-10-31", submitted_date="2026-11-01", merchant="QuickParts Traders", vendor_id="V04", category="purchase", amount_inr=12000, description="Replacement SSDs for build servers", payment_method="corporate_card", approver_id="E07"),
    D(id="T028", employee_id="E06", expense_date="2026-11-02", submitted_date="2026-11-03", merchant="Kaveri Tech Solutions", vendor_id="V03", category="purchase", amount_inr=60000, description="Network switch installation", po_number="PO-2026-0420", quote_count=1, approver_id="E07"),
    D(id="T029", employee_id="E01", expense_date="2026-11-03", submitted_date="2026-11-04", merchant="Hamper Studio", category="gift", city="Bengaluru", amount_inr=2500, description="Diwali gift hamper for client contact at Zenith Retail", attendee_count=1, approver_id="E04"),
    D(id="T030", employee_id="E01", expense_date="2026-11-04", submitted_date="2026-11-05", merchant="Titan World", category="gift", city="Bengaluru", amount_inr=6000, description="Wrist watch as thank-you gift for client procurement head", attendee_count=1, approver_id="E04"),
    D(id="T031", employee_id="E04", expense_date="2026-11-05", submitted_date="2026-11-06", merchant="Amazon Pay", category="gift", city="Bengaluru", amount_inr=5000, description="Five Amazon gift cards of INR 1,000 for client team after go-live", attendee_count=5, approver_id="E07"),
    D(id="T032", employee_id="E03", expense_date="2026-11-06", submitted_date="2026-11-07", merchant="Anand Sweets", category="gift", city="Bengaluru", amount_inr=1500, description="Box of sweets for the municipal fire safety inspector during office inspection", attendee_count=1, approver_id="E07"),
    D(id="T033", employee_id="E02", expense_date="2026-11-07", submitted_date="2026-11-08", merchant="Namdhari's Fresh", category="card_other", city="Bengaluru", amount_inr=3400, description="Weekly groceries for home, paid with corporate card by mistake; employee repaid on 2026-11-10", payment_method="corporate_card", approver_id="E07"),
    D(id="T034", employee_id="E05", expense_date="2026-11-08", submitted_date="2026-11-09", merchant="HDFC ATM, Koramangala", category="card_other", city="Bengaluru", amount_inr=5000, description="Cash withdrawal for team snacks", payment_method="corporate_card", approver_id="E02"),
    D(id="T035", employee_id="E02", expense_date="2026-11-09", submitted_date="2026-11-10", merchant="CloudNest SaaS", vendor_id="V05", category="card_other", city="Bengaluru", amount_inr=2000, description="Monthly CloudNest subscription for CI dashboards", payment_method="corporate_card", it_approved=1, approver_id="E07"),
    D(id="T036", employee_id="E01", expense_date="2026-11-10", submitted_date="2026-11-11", merchant="PixelForge Design", category="card_other", city="Bengaluru", amount_inr=1800, description="Monthly subscription to PixelForge design tool for sales decks", payment_method="corporate_card", it_approved=0, approver_id="E04"),
    D(id="T037", employee_id="E05", expense_date="2026-11-11", submitted_date="2026-11-12", merchant="Uber", category="taxi", city="Kolkata", amount_inr=650, description="Taxi from Kolkata airport to hotel for customer training", is_travel_day=1, approver_id="E02"),
    D(id="T038", employee_id="E01", expense_date="2026-11-15", submitted_date="2026-11-17", merchant="Uber", category="taxi", city="Bengaluru", amount_inr=540, description="Saturday ride to Phoenix Mall for personal shopping", is_travel_day=0, approver_id="E04"),
    D(id="T039", employee_id="E03", expense_date="2026-11-18", submitted_date="2026-11-19", merchant="Hyatt Centric", category="hotel", city="Bengaluru", amount_inr=6800, nights=1, description="Hotel for offsite, upgraded to a suite", is_travel_day=1, approver_id="E07"),
    D(id="T040", employee_id="E02", expense_date="2026-11-19", submitted_date="2026-11-20", merchant="Meghana Foods", category="meal", city="Bengaluru", amount_inr=3000, description="Team lunch to celebrate release, approved in advance by manager", is_travel_day=0, manager_approved=1, attendee_count=6, approver_id="E07"),
    D(id="T041", employee_id="E05", expense_date="2026-11-20", submitted_date="2026-11-21", merchant="Empire Restaurant", category="meal", city="Bengaluru", amount_inr=450, receipt_attached=0, description="Lunch at Empire Restaurant on a regular office day", is_travel_day=0, manager_approved=0, approver_id="E02"),
    D(id="T042", employee_id="E04", expense_date="2026-11-21", submitted_date="2026-11-22", merchant="Bombay Canteen", category="meal", city="Mumbai", amount_inr=2400, description="Meals for the day, regional sales review in Mumbai (food only)", is_travel_day=1, approver_id="E07"),
]

COLUMNS = [
    "id", "employee_id", "expense_date", "submitted_date", "merchant", "vendor_id", "category", "city",
    "amount_inr", "receipt_attached", "description", "is_travel_day", "nights", "flight_hours", "cabin_class",
    "distance_km", "attendees", "attendee_count", "business_purpose", "manager_approved", "pre_approved",
    "vp_approved", "approver_id", "payment_method", "po_number", "quote_count", "it_approved",
]
DEFAULTS = {"receipt_attached": 1, "is_travel_day": 0, "manager_approved": 0, "pre_approved": 0,
            "vp_approved": 0, "payment_method": "reimbursement", "it_approved": 0}


def seed(path: Path = DEFAULT_DB) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    if path.exists():
        path.unlink()
    con = sqlite3.connect(path)
    con.executescript(SCHEMA)
    con.executemany("INSERT INTO employees VALUES (?,?,?,?,?,?)", EMPLOYEES)
    con.executemany("INSERT INTO vendors VALUES (?,?,?,?,?)", VENDORS)
    rows = [tuple(t.get(c, DEFAULTS.get(c)) for c in COLUMNS) for t in TRANSACTIONS]
    con.executemany(f"INSERT INTO transactions ({','.join(COLUMNS)}) VALUES ({','.join('?' * len(COLUMNS))})", rows)
    con.commit()
    con.close()
    return path


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--path", type=Path, default=DEFAULT_DB)
    print(f"wrote {seed(ap.parse_args().path)}")
