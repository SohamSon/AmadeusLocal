"""Extended offline GDS reference data: Hotels, Car Rentals, Ancillaries, Interline (TGAD), and EMD Readiness (EGVD)."""

from __future__ import annotations

from typing import Any

# (code, name, group_brand, policy_summary)
HOTEL_CHAINS: list[tuple[str, str, str, str]] = [
    ("HL", "Hilton Hotels & Resorts", "Hilton", "Check-in 1500 / Check-out 1200. Free cancel 24h prior on BAR rates. Hilton Honors eligible."),
    ("HH", "Hilton Worldwide", "Hilton", "Umbrella brand for HL, DT, ES, GI, HU, HX, PY, RU, WA, CN."),
    ("DT", "DoubleTree by Hilton", "Hilton", "Check-in 1500 / Check-out 1200. Warm cookie on arrival. Cancel 24h prior."),
    ("MC", "Marriott Hotels", "Marriott", "Check-in 1500 / Check-out 1200. Marriott Bonvoy points eligible. Cancel 48h prior on flexible rates."),
    ("SI", "Sheraton Hotels & Resorts", "Marriott", "Check-in 1500 / Check-out 1200. Bonvoy eligible. Lounge access on Club floors."),
    ("WI", "Westin Hotels & Resorts", "Marriott", "Check-in 1500 / Check-out 1200. Heavenly Bed & wellness amenities."),
    ("JW", "JW Marriott", "Marriott", "Luxury tier. Check-in 1500 / Check-out 1200. Valet & spa available."),
    ("HI", "Holiday Inn", "IHG", "Check-in 1400 / Check-out 1200. Kids stay & eat free policy. IHG One Rewards eligible."),
    ("IC", "InterContinental Hotels", "IHG", "Check-in 1500 / Check-out 1200. Ambassador benefits eligible."),
    ("CP", "Crowne Plaza", "IHG", "Business-focused properties near hubs & convention centers."),
    ("HY", "Hyatt Hotels & Resorts", "Hyatt", "Check-in 1500 / Check-out 1200. World of Hyatt eligible."),
    ("RT", "Accor / Mercure & Novotel", "Accor", "ALL - Accor Live Limitless eligible. Flexible check-in options."),
    ("NV", "Novotel", "Accor", "Family & business rooms. Breakfast packages available."),
    ("RD", "Radisson Hotels", "Radisson", "Check-in 1400 / Check-out 1200. Radisson Rewards eligible."),
    ("TJ", "Taj Hotels", "IHCL", "Luxury Indian hospitality. Check-in 1400 / Check-out 1200. Airport transfers available."),
    ("OB", "Oberoi Hotels & Resorts", "Oberoi", "Ultra-luxury properties. Check-in 1400 / Check-out 1200. 24h butler service."),
    ("FS", "Four Seasons Hotels", "Four Seasons", "Luxury global properties. Cancel 24-48h prior depending on season."),
    ("SL", "Shangri-La Hotels", "Shangri-La", "Asian luxury hospitality. Golden Circle benefits eligible."),
]

# (property_code, chain_code, city_code, name, address, phone, rating, amenities, rate_bar, rate_cor, rate_gov, rate_pkg, currency, cancel_policy)
HOTELS: list[tuple[Any, ...]] = [
    ("HLLON123", "HL", "LON", "Hilton London Paddington", "146 Praed St, Paddington, London W2 1EE", "+44-20-7850-0500", "4*", "WIFI,GYM,RESTAURANT,LOUNGE,AIRPORT_LINK", 245.0, 199.0, 185.0, 229.0, "GBP", "CXL 24H PRIOR TO ARRIVAL 1800"),
    ("HLLHR101", "HL", "LHR", "Hilton London Heathrow Terminal 4", "Terminal 4, Hounslow TW6 3AF", "+44-20-8759-7755", "4*", "WIFI,GYM,POOL,SHUTTLE,BUSINESS_CTR", 185.0, 152.0, 140.0, 175.0, "GBP", "CXL 24H PRIOR TO ARRIVAL"),
    ("MCLON204", "MC", "LON", "London Marriott Hotel Grosvenor Square", "Grosvenor Sq, Mayfair, London W1K 6JP", "+44-20-7493-1232", "5*", "WIFI,GYM,RESTAURANT,BAR,VALET", 390.0, 325.0, 295.0, 360.0, "GBP", "CXL 48H PRIOR TO ARRIVAL"),
    ("ICLON305", "IC", "LON", "InterContinental London Park Lane", "1 Hamilton Pl, Park Ln, London W1J 7QY", "+44-20-7409-3131", "5*", "WIFI,SPA,GYM,LOUNGE,CONCIERGE", 420.0, 355.0, 330.0, 395.0, "GBP", "CXL 24H PRIOR TO ARRIVAL"),
    ("HLDEL101", "HL", "DEL", "Hilton New Delhi Janakpuri", "District Centre, Janakpuri, New Delhi 110058", "+91-11-4123-4123", "5*", "WIFI,POOL,GYM,SPA,RESTAURANT,SHUTTLE", 11500.0, 9200.0, 8400.0, 10500.0, "INR", "CXL 24H PRIOR TO 1400 LOCAL"),
    ("TJDEL201", "TJ", "DEL", "Taj Mahal Hotel New Delhi", "1 Mansingh Rd, New Delhi 110011", "+91-11-6656-6162", "5*", "WIFI,POOL,SPA,GYM,BUTLER,VALET", 24500.0, 19800.0, 18200.0, 22900.0, "INR", "CXL 48H PRIOR TO ARRIVAL"),
    ("MCDEL301", "MC", "DEL", "JW Marriott Hotel New Delhi Aerocity", "Asset Area 4, Hospitality District, Aerocity", "+91-11-4521-2121", "5*", "WIFI,POOL,SPA,GYM,AIRPORT_SHUTTLE", 16800.0, 13900.0, 12500.0, 15500.0, "INR", "CXL 24H PRIOR TO ARRIVAL"),
    ("HIDEL401", "HI", "DEL", "Holiday Inn New Delhi Intl Airport", "Asset Area 12, Aerocity, New Delhi 110037", "+91-11-4222-2000", "4*", "WIFI,POOL,GYM,RESTAURANT,SHUTTLE", 8900.0, 7400.0, 6800.0, 8200.0, "INR", "CXL 1800 DAY OF ARRIVAL"),
    ("TJBOM101", "TJ", "BOM", "The Taj Mahal Palace Mumbai", "Apollo Bunder, Colaba, Mumbai 400001", "+91-22-6665-3366", "5*", "WIFI,POOL,SPA,GYM,HARBOUR_VIEW,VALET", 28500.0, 23200.0, 21000.0, 26500.0, "INR", "CXL 48H PRIOR TO ARRIVAL"),
    ("HLBOM201", "HL", "BOM", "Hilton Mumbai International Airport", "Sahar Airport Rd, Andheri East, Mumbai 400099", "+91-22-2838-0000", "5*", "WIFI,POOL,GYM,SPA,SHUTTLE", 12500.0, 10200.0, 9400.0, 11800.0, "INR", "CXL 24H PRIOR TO ARRIVAL"),
    ("MCBOM301", "MC", "BOM", "JW Marriott Mumbai Sahar", "IA Project Rd, Chhatrapati Shivaji Intl Airport", "+91-22-6882-8888", "5*", "WIFI,POOL,SPA,GYM,RESTAURANT", 15900.0, 13100.0, 11900.0, 14800.0, "INR", "CXL 24H PRIOR TO ARRIVAL"),
    ("HLDXB101", "HL", "DXB", "Hilton Dubai Al Habtoor City", "Al Habtoor City, Sheikh Zayed Rd, Dubai", "+971-4-437-3333", "5*", "WIFI,POOL,SPA,GYM,KIDS_CLUB,VALET", 890.0, 720.0, 660.0, 810.0, "AED", "CXL 24H PRIOR TO ARRIVAL"),
    ("MCDXB201", "MC", "DXB", "JW Marriott Marquis Hotel Dubai", "Sheikh Zayed Rd, Business Bay, Dubai", "+971-4-414-0000", "5*", "WIFI,POOL,SPA,GYM,ROOFTOP_BAR", 1050.0, 860.0, 790.0, 960.0, "AED", "CXL 48H PRIOR TO ARRIVAL"),
    ("HYDXB301", "HY", "DXB", "Grand Hyatt Dubai", "Riyadh St, Oud Metha, Dubai", "+971-4-317-1234", "5*", "WIFI,POOL,SPA,GYM,CONVENTION_CTR", 820.0, 680.0, 620.0, 760.0, "AED", "CXL 24H PRIOR TO ARRIVAL"),
    ("HLSIN101", "HL", "SIN", "Hilton Singapore Orchard", "333 Orchard Rd, Singapore 238867", "+65-6737-4411", "5*", "WIFI,POOL,GYM,RESTAURANT,LOUNGE", 340.0, 285.0, 260.0, 315.0, "SGD", "CXL 24H PRIOR TO ARRIVAL"),
    ("MCSIN201", "MC", "SIN", "Singapore Marriott Tang Plaza", "320 Orchard Rd, Singapore 238865", "+65-6735-5800", "5*", "WIFI,POOL,GYM,SPA,RESTAURANT", 365.0, 305.0, 280.0, 340.0, "SGD", "CXL 48H PRIOR TO ARRIVAL"),
    ("HLJFK101", "HL", "JFK", "Hilton New York JFK Airport", "144-02 135th Ave, Jamaica, NY 11436", "+1-718-659-0200", "4*", "WIFI,GYM,SHUTTLE,BUSINESS_CTR", 215.0, 179.0, 165.0, 199.0, "USD", "CXL 24H PRIOR TO ARRIVAL"),
    ("HLNYC201", "HL", "NYC", "New York Hilton Midtown", "1335 Avenue of the Americas, New York, NY 10019", "+1-212-586-7000", "4*", "WIFI,GYM,RESTAURANT,LOUNGE", 320.0, 268.0, 245.0, 295.0, "USD", "CXL 48H PRIOR TO ARRIVAL"),
    ("MCNYC301", "MC", "NYC", "New York Marriott Marquis", "1535 Broadway, New York, NY 10036", "+1-212-398-1900", "4*", "WIFI,GYM,RESTAURANT,CONCIERGE", 345.0, 289.0, 265.0, 319.0, "USD", "CXL 48H PRIOR TO ARRIVAL"),
    ("HLPAR101", "HL", "PAR", "Hilton Paris Opera", "108 Rue Saint-Lazare, 75008 Paris", "+33-1-40-08-44-44", "5*", "WIFI,GYM,RESTAURANT,BAR", 335.0, 279.0, 255.0, 310.0, "EUR", "CXL 24H PRIOR TO ARRIVAL"),
    ("HLFRA101", "HL", "FRA", "Hilton Frankfurt Airport", "The Squaire, Am Flughafen, 60549 Frankfurt", "+49-69-2601-2000", "5*", "WIFI,SPA,GYM,DIRECT_TERMINAL_LINK", 240.0, 198.0, 180.0, 225.0, "EUR", "CXL 24H PRIOR TO ARRIVAL"),
    ("HLHND101", "HL", "HND", "Hilton Tokyo", "6-6-2 Nishi-Shinjuku, Shinjuku, Tokyo", "+81-3-3344-5111", "5*", "WIFI,POOL,SPA,GYM,SHUTTLE", 34500.0, 28900.0, 26500.0, 32000.0, "JPY", "CXL 24H PRIOR TO ARRIVAL"),
    ("HLSYD101", "HL", "SYD", "Hilton Sydney", "488 George St, Sydney NSW 2000", "+61-2-9266-2000", "5*", "WIFI,POOL,SPA,GYM,BAR", 310.0, 259.0, 238.0, 289.0, "AUD", "CXL 24H PRIOR TO ARRIVAL"),
    ("HLBKK101", "HL", "BKK", "Millennium Hilton Bangkok", "123 Charoennakorn Rd, Bangkok 10600", "+66-2-442-2000", "5*", "WIFI,POOL,SPA,GYM,RIVER_SHUTTLE", 5400.0, 4450.0, 4100.0, 4950.0, "THB", "CXL 24H PRIOR TO ARRIVAL"),
]

# (code, name, phone, coverage_info, equipment_info, policy_summary)
CAR_COMPANIES: list[tuple[str, str, str, str, str, str]] = [
    ("ZE", "Hertz", "+1-800-654-3131", "CDW/LDW, TP, LIS available at counter or prepaid.", "CST=Child Seat Toddler, CSI=Infant Seat, GPS=NeverLost, SKI=Ski Rack, HND=Hand Controls.", "Min age 21 (underage fee 21-24). Valid license + credit card deposit."),
    ("ZI", "Avis", "+1-800-331-1212", "LDW, ALI, PAI/PEP optional.", "CST=Child Seat, GPS=Satellite Nav, WIFI=Mobile Wi-Fi, ADR=Additional Driver.", "Min age 21. Major credit card required for security hold."),
    ("ZD", "Budget", "+1-800-527-0700", "LDW, SLI, RSG roadside assistance.", "CST=Child Seat, CBS=Booster Seat, GPS=Navigation.", "Min age 21. Unlimited mileage on most classes."),
    ("EP", "Europcar", "+44-371-384-9900", "CDW, THW, SCDW zero-excess upgrade.", "CST=Child Seat, GPS=Sat Nav, SNO=Snow Chains.", "Min age 21. Cross-border rules vary by EU zone."),
    ("SX", "Sixt", "+49-89-6606-0060", "LDW, TI, Supplemental Liability.", "CST=Child Seat, GPS=Nav, WIN=Winter Tires, ADD=Extra Driver.", "Min age 21 (25+ for luxury/premium SIPP)."),
    ("ET", "Enterprise", "+1-855-266-9289", "DW, SLP, RAP roadside protection.", "CST=Child Seat, GPS=Nav, SKI=Ski Rack.", "Min age 21. Pick-up service at city branches."),
    ("ZL", "National", "+1-844-382-6875", "LDW, SLP, Emerald Club benefits.", "CST=Child Seat, GPS=Nav, ADR=Additional Driver.", "Min age 21. One-way drop fees apply."),
    ("AL", "Alamo", "+1-844-354-6962", "CDW, EP Extended Protection.", "CST=Child Seat, CBS=Booster, GPS=Nav.", "Min age 21. Leisure & airport hubs."),
    ("ZR", "Dollar", "+1-800-800-4000", "LDW, LIS, PlatePass toll option.", "CST=Child Seat, GPS=Nav.", "Min age 20 (underage surcharge applies)."),
    ("ZT", "Thrifty", "+1-877-283-0898", "LDW, LIS, Wild Card deals.", "CST=Child Seat, GPS=Nav.", "Min age 20. Fuel full-to-full policy."),
]

# (loc_code, company_code, airport_code, name, address, hours, phone, tax_pct, surcharge, coverage_rate, currency, vehicles_json)
CAR_LOCATIONS: list[tuple[Any, ...]] = [
    ("ZELHR", "ZE", "LHR", "Hertz London Heathrow Airport", "Northern Perimeter Rd, Heathrow TW6 2QD", "0600-2359", "+44-20-8759-2481", 20.0, 28.0, 22.0, "GBP", '{"ECAR":48,"CCAR":62,"ICAR":74,"SCAR":89,"IFAR":95,"FCAR":115}'),
    ("ZILHR", "ZI", "LHR", "Avis London Heathrow Airport", "Northrop Rd, Heathrow TW6 2QA", "0600-2330", "+44-20-8897-9321", 20.0, 26.0, 21.0, "GBP", '{"ECAR":46,"CCAR":60,"ICAR":72,"SCAR":85,"IFAR":92,"FCAR":112}'),
    ("EPLHR", "EP", "LHR", "Europcar London Heathrow", "Bath Rd, Heathrow TW6 2AF", "0600-2359", "+44-371-384-1086", 20.0, 25.0, 20.0, "GBP", '{"ECAR":44,"CCAR":58,"ICAR":70,"IFAR":88,"FCAR":108}'),
    ("ZEPAR", "ZE", "PAR", "Hertz Paris CDG Terminal 2", "Aeroport Charles de Gaulle T2, Roissy", "0630-2330", "+33-1-48-62-75-30", 20.0, 32.0, 24.0, "EUR", '{"ECAR":52,"CCAR":66,"ICAR":79,"SCAR":94,"IFAR":102,"FCAR":125}'),
    ("ZECDQ", "ZE", "CDG", "Hertz Paris CDG Airport", "Aeroport Charles de Gaulle T2, Roissy", "0630-2330", "+33-1-48-62-75-30", 20.0, 32.0, 24.0, "EUR", '{"ECAR":52,"CCAR":66,"ICAR":79,"SCAR":94,"IFAR":102,"FCAR":125}'),
    ("ZEFRA", "ZE", "FRA", "Hertz Frankfurt Airport T1", "Airport Ring, Terminal 1, 60549 Frankfurt", "0600-2359", "+49-69-695-9720", 19.0, 29.0, 23.0, "EUR", '{"ECAR":50,"CCAR":64,"ICAR":78,"SCAR":96,"IFAR":105,"FCAR":132}'),
    ("SXFRA", "SX", "FRA", "Sixt Frankfurt Airport", "Terminal 1/2 Car Rental Ctr, 60549 Frankfurt", "0600-2359", "+49-89-6606-0060", 19.0, 30.0, 25.0, "EUR", '{"ECAR":47,"CCAR":61,"ICAR":75,"SCAR":92,"IFAR":99,"FCAR":128}'),
    ("ZEDXB", "ZE", "DXB", "Hertz Dubai Intl Airport T3", "Terminal 3 Arrivals, Dubai Intl Airport", "0000-2359", "+971-4-224-5222", 5.0, 45.0, 40.0, "AED", '{"ECAR":135,"CCAR":165,"ICAR":195,"IFAR":260,"FCAR":310}'),
    ("ZEDEL", "ZE", "DEL", "Hertz Delhi Intl Airport T3", "IGIA Terminal 3 Arrivals, New Delhi", "0000-2359", "+91-11-4963-8888", 18.0, 450.0, 350.0, "INR", '{"ECAR":2600,"CCAR":3200,"ICAR":3900,"IFAR":5400,"FCAR":6500}'),
    ("ZEJFK", "ZE", "JFK", "Hertz New York JFK Airport", "318 Federal Circle, Jamaica, NY 11430", "0000-2359", "+1-718-656-7600", 8.875, 22.0, 26.0, "USD", '{"ECAR":58,"CCAR":69,"ICAR":79,"SCAR":92,"IFAR":104,"FCAR":119}'),
    ("ZESIN", "ZE", "SIN", "Hertz Singapore Changi Airport", "Terminal 2/3 Arrival Hall, Singapore", "0700-2300", "+65-6734-4646", 9.0, 25.0, 22.0, "SGD", '{"ECAR":95,"CCAR":118,"ICAR":138,"IFAR":180,"FCAR":215}'),
    ("ZESYD", "ZE", "SYD", "Hertz Sydney Airport T1", "Keith Smith Ave, Mascot NSW 2020", "0600-2300", "+61-2-8337-7500", 10.0, 24.0, 21.0, "AUD", '{"ECAR":64,"CCAR":78,"ICAR":92,"IFAR":115,"FCAR":135}'),
]

# (carrier, ssr_code, rfisc, name, price_usd, emd_type, description)
ANCILLARY_CATALOG: list[tuple[str, str, str, str, float, str, str]] = [
    ("AI", "XBAG", "0GO", "Extra Checked Bag 23KG", 65.0, "EMD-A", "Additional checked baggage piece up to 23kg"),
    ("AI", "SEAT", "0B5", "Preferred Extra Legroom Seat", 45.0, "EMD-A", "Exit row / bulkhead extra legroom seat"),
    ("AI", "LOUG", "0BX", "Business Lounge Access", 55.0, "EMD-S", "Single-visit departure lounge voucher"),
    ("AI", "PETC", "0BT", "Pet in Cabin (up to 5KG)", 95.0, "EMD-A", "Small dog/cat in soft carrier under seat"),
    ("AI", "UMNR", "0BO", "Unaccompanied Minor Escort", 120.0, "EMD-A", "Dedicated escort service ages 5-12"),
    ("EK", "XBAG", "0GO", "Prepaid Excess Baggage 10KG", 140.0, "EMD-A", "Additional 10kg baggage allowance"),
    ("EK", "SEAT", "0B5", "Extra Legroom Seat Selection", 75.0, "EMD-A", "Preferred legroom window/aisle seat"),
    ("EK", "LOUG", "0BX", "Marhaba / Emirates Lounge Pass", 130.0, "EMD-S", "Airport lounge access pass"),
    ("EK", "WIFI", "0C1", "Full Flight High-Speed Wi-Fi", 20.0, "EMD-S", "Unlimited onboard connectivity"),
    ("EK", "PETC", "0BT", "Pet / Animal in Hold", 250.0, "EMD-A", "Temperature-controlled cargo animal transport"),
    ("BA", "XBAG", "0GO", "Additional Checked Bag 23KG", 80.0, "EMD-A", "Extra piece checked luggage"),
    ("BA", "SEAT", "0B5", "Preferred Seat Reservation", 50.0, "EMD-A", "Pre-reserved seat in cabin"),
    ("BA", "PRIO", "05Z", "Fast Track Priority Boarding", 35.0, "EMD-A", "Group 1 priority boarding & security"),
    ("BA", "UMNR", "0BO", "Skyflyer Solo Assistance", 110.0, "EMD-A", "Minor escort service"),
    ("LH", "XBAG", "0GO", "First/Extra Checked Bag 23KG", 70.0, "EMD-A", "Extra piece baggage"),
    ("LH", "SEAT", "0B5", "Classic / Extra Legroom Seat", 48.0, "EMD-A", "Advance seat selection"),
    ("LH", "LOUG", "0BX", "Lufthansa Business Lounge", 65.0, "EMD-S", "Lounge entry voucher"),
    ("SQ", "XBAG", "0GO", "Prepaid Additional Baggage 10KG", 110.0, "EMD-A", "Prepaid extra baggage"),
    ("SQ", "SEAT", "0B5", "Forward Zone / Legroom Seat", 55.0, "EMD-A", "Preferred cabin seat"),
    ("QR", "XBAG", "0GO", "Extra Baggage 15KG", 125.0, "EMD-A", "Discounted online/GDS baggage"),
    ("QR", "LOUG", "0BX", "Al Mourjan / Oryx Lounge", 110.0, "EMD-S", "Lounge pass"),
    ("6E", "XBAG", "0GO", "Prepaid Baggage 10KG", 40.0, "EMD-A", "Domestic/intl prepaid baggage"),
    ("6E", "VGML", "0B3", "Pre-booked Hot Meal + Beverage", 12.0, "EMD-A", "Vegetarian meal combo"),
    ("6E", "SEAT", "0B5", "IndiGo XL Front/Exit Seat", 18.0, "EMD-A", "Extra legroom seat"),
    ("YY", "XBAG", "0GO", "Extra Checked Bag 23KG", 75.0, "EMD-A", "Standard extra baggage piece"),
    ("YY", "SEAT", "0B5", "Advance Seat Selection", 40.0, "EMD-A", "Preferred seat assignment"),
    ("YY", "PETC", "0BT", "Pet in Cabin", 100.0, "EMD-A", "Pet in cabin fee"),
    ("YY", "UMNR", "0BO", "Unaccompanied Minor Fee", 100.0, "EMD-A", "UMNR escort service"),
    ("YY", "WCHR", "0B1", "Wheelchair Assistance (No Fee)", 0.0, "EMD-S", "Complimentary ramp wheelchair SSR"),
]

# (validating_carrier, partner_carrier, flags)  T=Ticketing, P=Paper, E=E-Ticket, D=Interline Bag/MCT
INTERLINE_AGREEMENTS: list[tuple[str, str, str]] = [
    ("BA", "UA", "TPED"), ("BA", "AA", "TPED"), ("BA", "AI", "TED"), ("BA", "EK", "ED"),
    ("BA", "QF", "TPED"), ("BA", "LH", "TED"), ("BA", "QR", "TPED"), ("BA", "IB", "TPED"),
    ("AI", "LH", "TPED"), ("AI", "SQ", "TPED"), ("AI", "UA", "TPED"), ("AI", "EK", "ED"),
    ("AI", "BA", "TED"), ("AI", "AF", "ED"), ("AI", "NH", "TPED"), ("AI", "TK", "TPED"),
    ("EK", "QF", "TPED"), ("EK", "AC", "TPED"), ("EK", "AI", "ED"), ("EK", "UA", "TPED"),
    ("EK", "BA", "ED"), ("EK", "LH", "ED"), ("EK", "JL", "TPED"), ("EK", "SA", "TED"),
    ("LH", "UA", "TPED"), ("LH", "AC", "TPED"), ("LH", "AI", "TPED"), ("LH", "SQ", "TPED"),
    ("LH", "LX", "TPED"), ("LH", "OS", "TPED"), ("LH", "NH", "TPED"), ("LH", "TK", "TPED"),
    ("SQ", "AI", "TPED"), ("SQ", "LH", "TPED"), ("SQ", "UA", "TPED"), ("SQ", "NZ", "TPED"),
    ("QR", "BA", "TPED"), ("QR", "AA", "TPED"), ("QR", "CX", "TPED"), ("QR", "IB", "TPED"),
    ("AF", "KL", "TPED"), ("AF", "DL", "TPED"), ("AF", "VS", "TPED"), ("AF", "KE", "TPED"),
    ("AA", "BA", "TPED"), ("AA", "QR", "TPED"), ("AA", "JL", "TPED"), ("AA", "CX", "TPED"),
    ("UA", "LH", "TPED"), ("UA", "AI", "TPED"), ("UA", "NH", "TPED"), ("UA", "SQ", "TPED"),
    ("DL", "AF", "TPED"), ("DL", "KL", "TPED"), ("DL", "VS", "TPED"), ("DL", "KE", "TPED"),
]

# (country_code, carrier, emd_a, emd_s, notes)
EMD_READY_CARRIERS: list[tuple[str, str, int, int, str]] = [
    ("IN", "AI", 1, 1, "Full EMD-A/S enabled (BSP India)"),
    ("IN", "6E", 1, 1, "Ancillary EMD-A/S enabled"),
    ("IN", "EK", 1, 1, "Full EMD-A/S enabled"),
    ("IN", "QR", 1, 1, "Full EMD-A/S enabled"),
    ("IN", "EY", 1, 1, "Full EMD-A/S enabled"),
    ("IN", "BA", 1, 1, "Full EMD-A/S enabled"),
    ("IN", "LH", 1, 1, "Full EMD-A/S enabled"),
    ("IN", "AF", 1, 1, "Full EMD-A/S enabled"),
    ("IN", "KL", 1, 1, "Full EMD-A/S enabled"),
    ("IN", "SQ", 1, 1, "Full EMD-A/S enabled"),
    ("IN", "TG", 1, 1, "EMD-A/S enabled"),
    ("IN", "TK", 1, 1, "Full EMD-A/S enabled"),
    ("IN", "CX", 1, 1, "EMD-A/S enabled"),
    ("IN", "NH", 1, 1, "EMD-A/S enabled"),
    ("US", "AA", 1, 1, "ARC EMD-A/S enabled"),
    ("US", "UA", 1, 1, "ARC EMD-A/S enabled"),
    ("US", "DL", 1, 1, "ARC EMD-A/S enabled"),
    ("US", "BA", 1, 1, "ARC EMD-A/S enabled"),
    ("US", "LH", 1, 1, "ARC EMD-A/S enabled"),
    ("US", "EK", 1, 1, "ARC EMD-A/S enabled"),
    ("GB", "BA", 1, 1, "BSP UK EMD-A/S enabled"),
    ("GB", "VS", 1, 1, "BSP UK EMD-A/S enabled"),
    ("GB", "LH", 1, 1, "BSP UK EMD-A/S enabled"),
    ("GB", "EK", 1, 1, "BSP UK EMD-A/S enabled"),
    ("AE", "EK", 1, 1, "BSP UAE EMD-A/S enabled"),
    ("AE", "EY", 1, 1, "BSP UAE EMD-A/S enabled"),
    ("AE", "QR", 1, 1, "BSP UAE EMD-A/S enabled"),
    ("DE", "LH", 1, 1, "BSP DE EMD-A/S enabled"),
    ("SG", "SQ", 1, 1, "BSP SG EMD-A/S enabled"),
]

FARE_FAMILIES: dict[str, dict[str, Any]] = {
    "LIGHT": {"mult": 0.86, "baggage": "0PC", "refundable": 0, "change_fee_pct": 0.30, "seat": "PAID", "desc": "Carry-on only, changes with fee, non-refundable"},
    "CLASSIC": {"mult": 1.00, "baggage": "1PC", "refundable": 0, "change_fee_pct": 0.15, "seat": "STANDARD", "desc": "1 checked bag, standard seat, changeable with fee"},
    "FLEX": {"mult": 1.28, "baggage": "2PC", "refundable": 1, "change_fee_pct": 0.00, "seat": "PREFERRED", "desc": "2 checked bags, free changes, refundable"},
    "BUSINESS": {"mult": 2.95, "baggage": "2PC", "refundable": 1, "change_fee_pct": 0.00, "seat": "LIE-FLAT", "desc": "Lounge, priority boarding, lie-flat/business cabin"},
    "FIRST": {"mult": 5.40, "baggage": "3PC", "refundable": 1, "change_fee_pct": 0.00, "seat": "SUITE", "desc": "Private suite, chauffeur, fine dining, full flex"},
}

SIPP_NAMES: dict[str, str] = {
    "ECAR": "Economy 2/4-Door Manual AC",
    "EDAR": "Economy 2/4-Door Auto AC",
    "CCAR": "Compact 2/4-Door Manual AC",
    "CDAR": "Compact 2/4-Door Auto AC",
    "ICAR": "Intermediate Sedan AC",
    "IDAR": "Intermediate Auto Sedan AC",
    "SCAR": "Standard Sedan AC",
    "FCAR": "Full-Size Sedan AC",
    "IFAR": "Intermediate SUV AC",
    "SFAR": "Standard SUV AC",
    "PFAR": "Premium SUV AC",
    "PCAR": "Premium Luxury Sedan AC",
    "LCAR": "Luxury Sedan AC",
    "MVAR": "Minivan 7-Pax AC",
}
