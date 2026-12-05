"""Static master data for the fictional ALFA Integrated Services Company (all names are fictional)."""
from datetime import date

CUSTOMERS = [
    # code, EN, AR, city, credit_limit, terms
    ("C001", "Najd Horizon Development Co.", "شركة أفق نجد للتطوير", "Jeddah", 4000000, 60),
    ("C002", "Jabal Noor Hospitality Group", "مجموعة جبل النور للضيافة", "Makkah", 3000000, 45),
    ("C003", "Tihama Industrial Holdings", "تهامة القابضة الصناعية", "Jeddah", 2500000, 60),
    ("C004", "Al-Wadi Retail Group", "مجموعة الوادي للتجزئة", "Jeddah", 1000000, 30),
    ("C005", "Corniche Medical Services Co.", "شركة الكورنيش للخدمات الطبية", "Jeddah", 1500000, 90),
    ("C006", "Hijaz Logistics Partners", "شركاء الحجاز للخدمات اللوجستية", "Jeddah", 1200000, 45),
    ("C007", "Red Dune Energy Services", "الكثيب الأحمر لخدمات الطاقة", "Yanbu", 500000, 60),
    ("C008", "Safa Education Foundation", "مؤسسة الصفا التعليمية", "Taif", 400000, 45),
]

SUPPLIERS = [
    ("S001", "Gulf Steel & Cement Trading", "الخليج لتجارة الحديد والإسمنت", "Jeddah", 45, "materials"),
    ("S002", "Al-Baraka Food Supplies", "البركة للمواد الغذائية", "Jeddah", 30, "food"),
    ("S003", "Hijaz Heavy Equipment Rental", "الحجاز لتأجير المعدات الثقيلة", "Jeddah", 45, "equipment"),
    ("S004", "Najm Transport & Freight", "نجم للنقل والشحن", "Jeddah", 30, "transport"),
    ("S005", "Tamkeen Civil Subcontracting", "تمكين لمقاولات الباطن المدنية", "Jeddah", 60, "subcontract"),
    ("S006", "Bassam MEP & Maintenance Contractors", "بسام لمقاولات الكهروميكانيك والصيانة", "Jeddah", 60, "subcontract"),
    ("S007", "Omran Properties", "عمران العقارية", "Jeddah", 30, "rent"),
    ("S008", "Wajhat Power & Water Services", "وجهات لخدمات الكهرباء والمياه", "Jeddah", 30, "utilities"),
    ("S009", "Mizan Audit & Advisory", "ميزان للمراجعة والاستشارات", "Jeddah", 30, "professional"),
    ("S010", "Netaq IT Solutions", "نطاق لحلول تقنية المعلومات", "Jeddah", 30, "it"),
    ("S011", "Takaful Demo Insurance Co.", "تكافل التجريبية للتأمين", "Riyadh", 30, "insurance"),
    ("S012", "Raha Spare Parts Trading", "راحة لتجارة قطع الغيار", "Jeddah", 45, "spares"),
    ("S013", "Rukn Facilities Maintenance", "ركن لصيانة المرافق", "Jeddah", 30, "repairs"),
    ("S014", "Sahm Heavy Machinery Dealers", "سهم لوكلاء الآلات الثقيلة", "Dammam", 30, "capex"),
    ("S015", "Ethra Creative Agency", "إثراء للدعاية والإعلان", "Jeddah", 30, "marketing"),
    ("S016", "Safar Corporate Travel", "سفر لخدمات السفر للشركات", "Jeddah", 30, "travel"),
    ("S017", "Taif Catering Staffing Services", "الطائف لخدمات عمالة الإعاشة", "Taif", 45, "subcontract"),
    ("S018", "Sultan Office & Stationery", "سلطان للمستلزمات المكتبية", "Jeddah", 30, "other"),
    ("S019", "Al-Fajr Building Materials Wholesale", "الفجر لتجارة مواد البناء بالجملة", "Jeddah", 45, "trading"),
]

# project: code, EN, AR, customer, activity, revenue_account, cost_center, contract, budget_cost, prior_cost,
#          prior_invoiced, cost_to_complete, retention_pct, units, unit_name, start, end
PROJECTS = [
    ("P25-001", "Jeddah Logistics Hub Construction", "إنشاء مركز جدة اللوجستي", "C001", "Contracting", "4101", "CON",
     9500000, 7400000, 0, 0, 4700000, 10.0, 0, "", date(2025, 1, 5), date(2026, 12, 31)),
    ("P25-002", "Hajj Season Catering - Makkah Camps", "إعاشة موسم الحج - مخيمات مكة", "C002", "Catering", "4102", "CAT",
     3300000, 2150000, 0, 0, 100000, 5.0, 300000, "meal", date(2025, 2, 1), date(2025, 12, 31)),
    ("P25-003", "Industrial Plant Maintenance and Operations", "صيانة وتشغيل المصنع الصناعي", "C003", "Maintenance", "4105", "MNT",
     2400000, 1350000, 0, 0, 0, 0.0, 0, "", date(2025, 1, 1), date(2025, 12, 31)),
    ("P25-004", "Hospital Catering Services Contract", "عقد خدمات الإعاشة للمستشفى", "C005", "Catering", "4102", "CAT",
     2400000, 1700000, 0, 0, 900000, 5.0, 160000, "meal", date(2025, 1, 1), date(2026, 12, 31)),
    ("P25-005", "Fleet and Transport Services Agreement", "اتفاقية خدمات النقل والأسطول", "C006", "Logistics", "4104", "LOG",
     2200000, 1250000, 0, 0, 640000, 0.0, 0, "", date(2025, 1, 1), date(2026, 12, 31)),
    ("P25-006", "Building Materials Supply Framework", "اتفاقية توريد مواد البناء", "C004", "Trading", "4103", "PRC",
     1200000, 780000, 0, 0, 220000, 0.0, 0, "", date(2025, 1, 1), date(2026, 3, 31)),
]

# revenue invoiced FY25 (gross of credit notes, SAR ex VAT)
PROJECT_REVENUE = {"P25-001": 3345000, "P25-002": 3150000, "P25-003": 2400000,
                   "P25-004": 1200000, "P25-005": 1120000, "P25-006": 850000}
CREDIT_NOTES = {"P25-001": (45000, 10, 10), "P25-005": (20000, 11, 12)}  # net, month, day (month after invoice)

REV_WEIGHTS = {
    "P25-001": [6, 7, 8, 8, 9, 9, 9, 10, 10, 10, 7, 7],
    "P25-002": [3, 5, 14, 4, 20, 30, 8, 2, 3, 4, 4, 3],
    "P25-003": [1] * 12,
    "P25-004": [1, 1, 1.3, 1, 1, 1, 1, 1, 1, 1, 1, 1],
    "P25-005": [0.8, 0.8, 1, 1.2, 1.1, 1.1, 0.9, 0.8, 1, 1.2, 1.2, 1.3],
    "P25-006": [0.5, 0.7, 1.5, 0.6, 1.3, 0.6, 0.9, 1.2, 0.8, 1.4, 0.7, 0.8],
}

# direct cost matrix per project (SAR): materials, labor, equipment, transport, subcontract
COST_MATRIX = {
    "P25-001": (1150000, 330000, 340000, 130000, 850000),
    "P25-002": (900000, 580000, 90000, 120000, 300000),
    "P25-003": (120000, 430000, 110000, 60000, 550000),
    "P25-004": (350000, 250000, 20000, 40000, 220000),
    "P25-005": (80000, 120000, 120000, 220000, 80000),
    "P25-006": (300000, 90000, 20000, 130000, 0),
}
SUB_SUPPLIER = {"P25-001": "S005", "P25-002": "S017", "P25-003": "S006", "P25-004": "S017", "P25-005": "S006", "P25-006": "S006"}

# inventory items: sku, EN, AR, unit, gl, opening_value, closing_value, unit_price, issues{project:value}
INVENTORY = [
    ("ITM-001", "Reinforcement Steel", "حديد التسليح", "ton", "1301", 120000, 130000, 3200, {"P25-001": 600000}),
    ("ITM-002", "Cement and Aggregates", "إسمنت وركام", "ton", "1301", 80000, 80000, 280, {"P25-001": 400000}),
    ("ITM-003", "Electrical and MEP Fittings", "تجهيزات كهرباء وميكانيكا", "lot", "1301", 50000, 50000, 1500, {"P25-001": 150000}),
    ("ITM-011", "Rice, Pasta and Grains", "أرز ومكرونة وحبوب", "kg", "1302", 35000, 40000, 4.5, {"P25-002": 280000, "P25-004": 110000}),
    ("ITM-012", "Frozen Meat and Poultry", "لحوم ودواجن مجمدة", "kg", "1302", 30000, 40000, 22, {"P25-002": 420000, "P25-004": 150000}),
    ("ITM-013", "Vegetables, Dairy and Packaging", "خضروات وألبان وتغليف", "kg", "1302", 25000, 30000, 6, {"P25-002": 200000, "P25-004": 90000}),
    ("ITM-021", "Mechanical Spare Parts", "قطع غيار ميكانيكية", "lot", "1303", 50000, 55000, 850, {"P25-003": 80000, "P25-005": 50000}),
    ("ITM-022", "Consumables and PPE", "مستهلكات ومعدات وقاية", "lot", "1303", 30000, 35000, 120, {"P25-003": 40000, "P25-005": 30000}),
    ("ITM-031", "Building Supplies (Trading)", "مواد بناء (تجارة)", "lot", "1304", 100000, 105000, 600, {"P25-006": 180000}),
    ("ITM-032", "Tools and Hardware", "أدوات وعدد", "lot", "1304", 80000, 85000, 350, {"P25-006": 120000}),
]
MATERIAL_SUPPLIER = {"1301": "S001", "1302": "S002", "1303": "S012", "1304": "S019"}

OPENING_AR = [  # customer, date, gross
    ("C001", date(2024, 10, 20), 300000), ("C001", date(2024, 12, 5), 300000),
    ("C002", date(2024, 11, 25), 250000),
    ("C003", date(2024, 11, 30), 150000), ("C003", date(2024, 12, 15), 150000),
    ("C004", date(2024, 12, 20), 180000),
    ("C005", date(2024, 10, 15), 110000), ("C005", date(2024, 12, 10), 110000),
    ("C006", date(2024, 12, 18), 150000),
    ("C007", date(2024, 8, 15), 200000),
    ("C008", date(2024, 10, 30), 100000),
]
AR_TARGET = {"C001": 700000, "C002": 520000, "C003": 350000, "C004": 190000, "C005": 240000,
             "C006": 170000, "C007": 200000, "C008": 30000}
AR_LAG = {"C001": (5, 15), "C002": (0, 10), "C003": (8, 18), "C004": (0, 6), "C005": (10, 25),
          "C006": (2, 12), "C007": (30, 40), "C008": (5, 15)}

OPENING_AP = [
    ("S001", date(2024, 11, 20), 125000), ("S001", date(2024, 12, 10), 125000), ("S002", date(2024, 12, 5), 170000),
    ("S003", date(2024, 11, 28), 120000), ("S004", date(2024, 12, 12), 80000), ("S005", date(2024, 10, 31), 150000),
    ("S005", date(2024, 12, 2), 150000), ("S006", date(2024, 12, 10), 110000), ("S008", date(2024, 12, 20), 20000),
    ("S009", date(2024, 11, 15), 40000), ("S010", date(2024, 12, 1), 25000), ("S012", date(2024, 12, 15), 60000),
    ("S017", date(2024, 11, 30), 100000), ("S019", date(2024, 12, 8), 55000),
]

# opening fixed assets: code, name, category, cost, accum, nominal life years, salvage pct, cost center, acq date
OPENING_ASSETS = [
    ("FA-0001", "Head Office Fit-out", "LHI", 350000, 140000, 10, 0.0, "ADM", date(2021, 3, 1)),
    ("FA-0002", "Jeddah Warehouse Fit-out", "LHI", 250000, 110000, 10, 0.0, "OPS", date(2021, 9, 1)),
    ("FA-0003", "Tower Crane 40T", "HVY", 600000, 260000, 12, 0.20, "CON", date(2020, 6, 1)),
    ("FA-0004", "Wheel Loader", "HVY", 450000, 190000, 12, 0.20, "CON", date(2021, 2, 1)),
    ("FA-0005", "Concrete Mixers (3 units)", "HVY", 350000, 150000, 12, 0.20, "CON", date(2021, 7, 1)),
    ("FA-0006", "Delivery Trucks (4 units)", "VEH", 450000, 260000, 8, 0.25, "LOG", date(2020, 10, 1)),
    ("FA-0007", "Pickup Vehicles (5 units)", "VEH", 250000, 140000, 8, 0.25, "OPS", date(2021, 4, 1)),
    ("FA-0008", "Central Kitchen Line", "CAT", 300000, 170000, 10, 0.10, "CAT", date(2020, 8, 1)),
    ("FA-0009", "Cold Rooms (2 units)", "CAT", 150000, 80000, 10, 0.10, "CAT", date(2021, 1, 1)),
    ("FA-0010", "Office Furniture", "FUR", 200000, 130000, 10, 0.0, "ADM", date(2020, 5, 1)),
    ("FA-0011", "Servers and Laptops", "ITE", 280000, 170000, 5, 0.0, "ADM", date(2022, 6, 1)),
    ("FA-0012", "Prefab Accommodation Units", "CMP", 400000, 280000, 12, 0.10, "OPS", date(2019, 11, 1)),
]
# FY2025 additions: code, name, category, cost, life years, salvage pct, cost center, date
ASSET_ADDITIONS = [
    ("FA-0013", "Excavator 20T", "HVY", 210000, 12, 0.15, "CON", date(2025, 3, 12)),
    ("FA-0014", "Delivery Trucks (2 units)", "VEH", 120000, 8, 0.20, "LOG", date(2025, 6, 5)),
    ("FA-0015", "Combi Oven and Kitchen Equipment", "CAT", 70000, 10, 0.10, "CAT", date(2025, 4, 20)),
    ("FA-0016", "ERP Server and Workstations", "ITE", 30000, 4, 0.0, "ADM", date(2025, 9, 1)),
    ("FA-0017", "Office Furniture - Phase 2", "FUR", 20000, 10, 0.0, "ADM", date(2025, 10, 20)),
]
ASSET_CATEGORIES = [
    ("LHI", "Leasehold Improvements", "تحسينات مباني مستأجرة", "1501", "1551", 120),
    ("HVY", "Heavy Equipment", "معدات ثقيلة", "1502", "1552", 144),
    ("VEH", "Vehicles", "مركبات", "1503", "1553", 96),
    ("CAT", "Catering and Kitchen Equipment", "معدات الإعاشة والمطابخ", "1504", "1554", 120),
    ("FUR", "Furniture and Office Equipment", "أثاث ومعدات مكتبية", "1505", "1555", 120),
    ("ITE", "IT Equipment", "أجهزة تقنية المعلومات", "1506", "1556", 60),
    ("CMP", "Camp Accommodation Units", "وحدات سكن المعسكرات", "1507", "1557", 144),
]

# FY2024 comparatives (demonstration inputs, unaudited)
PRIOR_YEAR_2024 = {
    "revenue": 10800000, "direct_costs": 7500000, "opex": 2250000, "depreciation": 280000,
    "finance_costs": 240000, "zakat": 40000, "net_profit": 490000,
    "ebitda": 1050000,
}
