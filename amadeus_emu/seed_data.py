"""Rich offline aviation reference data, routes, schedules, fares, MCT, and Timatic rules."""

from __future__ import annotations

import json
import math
from typing import Any

from .db import LocalDB, utc_now_iso

AIRPORTS: list[tuple[Any, ...]] = [
    # (iata, icao, name, city, country, cc, lat, lon, elev, tz)
    # India
    ("DEL", "VIDP", "Indira Gandhi Intl", "Delhi", "India", "IN", 28.5562, 77.1000, 777, "Asia/Kolkata"),
    ("BOM", "VABB", "Chhatrapati Shivaji Maharaj Intl", "Mumbai", "India", "IN", 19.0896, 72.8656, 39, "Asia/Kolkata"),
    ("BLR", "VOBL", "Kempegowda Intl", "Bengaluru", "India", "IN", 13.1986, 77.7066, 3000, "Asia/Kolkata"),
    ("HYD", "VOHS", "Rajiv Gandhi Intl", "Hyderabad", "India", "IN", 17.2403, 78.4294, 2024, "Asia/Kolkata"),
    ("MAA", "VOMM", "Chennai Intl", "Chennai", "India", "IN", 12.9941, 80.1709, 52, "Asia/Kolkata"),
    ("CCU", "VECC", "Netaji Subhas Chandra Bose Intl", "Kolkata", "India", "IN", 22.6547, 88.4467, 16, "Asia/Kolkata"),
    ("COK", "VOCI", "Cochin Intl", "Kochi", "India", "IN", 10.1520, 76.4019, 30, "Asia/Kolkata"),
    ("AMD", "VAAH", "Sardar Vallabhbhai Patel Intl", "Ahmedabad", "India", "IN", 23.0772, 72.6347, 189, "Asia/Kolkata"),
    ("PNQ", "VAPO", "Pune Airport", "Pune", "India", "IN", 18.5821, 73.9197, 1942, "Asia/Kolkata"),
    ("GOI", "VOGO", "Dabolim Airport", "Goa", "India", "IN", 15.3808, 73.8314, 150, "Asia/Kolkata"),
    ("GOX", "VOGA", "Manohar Intl Mopa", "Goa", "India", "IN", 15.7364, 73.8686, 560, "Asia/Kolkata"),
    ("JAI", "VIJP", "Jaipur Intl", "Jaipur", "India", "IN", 26.8242, 75.8122, 1263, "Asia/Kolkata"),
    ("ATQ", "VIAR", "Sri Guru Ram Dass Jee Intl", "Amritsar", "India", "IN", 31.7096, 74.7973, 756, "Asia/Kolkata"),
    ("TRV", "VOTV", "Thiruvananthapuram Intl", "Trivandrum", "India", "IN", 8.4821, 76.9201, 15, "Asia/Kolkata"),
    ("LKO", "VILK", "Chaudhary Charan Singh Intl", "Lucknow", "India", "IN", 26.7606, 80.8893, 410, "Asia/Kolkata"),
    ("GAU", "VEGT", "Lokpriya Gopinath Bordoloi Intl", "Guwahati", "India", "IN", 26.1061, 91.5859, 162, "Asia/Kolkata"),
    # Middle East
    ("DXB", "OMDB", "Dubai Intl", "Dubai", "United Arab Emirates", "AE", 25.2532, 55.3657, 62, "Asia/Dubai"),
    ("AUH", "OMAA", "Zayed Intl", "Abu Dhabi", "United Arab Emirates", "AE", 24.4330, 54.6511, 88, "Asia/Dubai"),
    ("SHJ", "OMSJ", "Sharjah Intl", "Sharjah", "United Arab Emirates", "AE", 25.3286, 55.5172, 111, "Asia/Dubai"),
    ("DOH", "OTHH", "Hamad Intl", "Doha", "Qatar", "QA", 25.2731, 51.6081, 13, "Asia/Qatar"),
    ("MCT", "OOMS", "Muscat Intl", "Muscat", "Oman", "OM", 23.5933, 58.2844, 48, "Asia/Muscat"),
    ("BAH", "OBBI", "Bahrain Intl", "Manama", "Bahrain", "BH", 26.2708, 50.6336, 6, "Asia/Bahrain"),
    ("KWI", "OKKK", "Kuwait Intl", "Kuwait City", "Kuwait", "KW", 29.2266, 47.9689, 206, "Asia/Kuwait"),
    ("RUH", "OERK", "King Khalid Intl", "Riyadh", "Saudi Arabia", "SA", 24.9576, 46.6988, 2049, "Asia/Riyadh"),
    ("JED", "OEJN", "King Abdulaziz Intl", "Jeddah", "Saudi Arabia", "SA", 21.6796, 39.1565, 48, "Asia/Riyadh"),
    ("AMM", "OJAI", "Queen Alia Intl", "Amman", "Jordan", "JO", 31.7226, 35.9932, 2395, "Asia/Amman"),
    ("TLV", "LLBG", "Ben Gurion Intl", "Tel Aviv", "Israel", "IL", 32.0055, 34.8854, 135, "Asia/Jerusalem"),
    # Europe
    ("LHR", "EGLL", "London Heathrow", "London", "United Kingdom", "GB", 51.4700, -0.4543, 83, "Europe/London"),
    ("LGW", "EGKK", "London Gatwick", "London", "United Kingdom", "GB", 51.1537, -0.1821, 202, "Europe/London"),
    ("STN", "EGSS", "London Stansted", "London", "United Kingdom", "GB", 51.8860, 0.2389, 348, "Europe/London"),
    ("MAN", "EGCC", "Manchester Airport", "Manchester", "United Kingdom", "GB", 53.3537, -2.2750, 257, "Europe/London"),
    ("EDI", "EGPH", "Edinburgh Airport", "Edinburgh", "United Kingdom", "GB", 55.9508, -3.3615, 136, "Europe/London"),
    ("CDG", "LFPG", "Paris Charles de Gaulle", "Paris", "France", "FR", 49.0097, 2.5479, 392, "Europe/Paris"),
    ("ORY", "LFPO", "Paris Orly", "Paris", "France", "FR", 48.7233, 2.3794, 291, "Europe/Paris"),
    ("FRA", "EDDF", "Frankfurt am Main", "Frankfurt", "Germany", "DE", 50.0379, 8.5622, 364, "Europe/Berlin"),
    ("MUC", "EDDM", "Munich Airport", "Munich", "Germany", "DE", 48.3537, 11.7750, 1487, "Europe/Berlin"),
    ("BER", "EDDB", "Berlin Brandenburg", "Berlin", "Germany", "DE", 52.3667, 13.5033, 157, "Europe/Berlin"),
    ("AMS", "EHAM", "Amsterdam Schiphol", "Amsterdam", "Netherlands", "NL", 52.3105, 4.7683, -11, "Europe/Amsterdam"),
    ("ZRH", "LSZH", "Zurich Airport", "Zurich", "Switzerland", "CH", 47.4647, 8.5492, 1416, "Europe/Zurich"),
    ("GVA", "LSGG", "Geneva Airport", "Geneva", "Switzerland", "CH", 46.2381, 6.1089, 1411, "Europe/Zurich"),
    ("VIE", "LOWW", "Vienna Intl", "Vienna", "Austria", "AT", 48.1103, 16.5697, 600, "Europe/Vienna"),
    ("FCO", "LIRF", "Rome Fiumicino", "Rome", "Italy", "IT", 41.8003, 12.2389, 13, "Europe/Rome"),
    ("MXP", "LIMC", "Milan Malpensa", "Milan", "Italy", "IT", 45.6301, 8.7255, 768, "Europe/Rome"),
    ("MAD", "LEMD", "Adolfo Suarez Madrid-Barajas", "Madrid", "Spain", "ES", 40.4983, -3.5676, 2000, "Europe/Madrid"),
    ("BCN", "LEBL", "Barcelona El Prat", "Barcelona", "Spain", "ES", 41.2974, 2.0833, 12, "Europe/Madrid"),
    ("LIS", "LPPT", "Humberto Delgado", "Lisbon", "Portugal", "PT", 38.7742, -9.1342, 374, "Europe/Lisbon"),
    ("DUB", "EIDW", "Dublin Airport", "Dublin", "Ireland", "IE", 53.4213, -6.2701, 242, "Europe/Dublin"),
    ("BRU", "EBBR", "Brussels Airport", "Brussels", "Belgium", "BE", 50.9014, 4.4844, 184, "Europe/Brussels"),
    ("CPH", "EKCH", "Copenhagen Airport", "Copenhagen", "Denmark", "DK", 55.6180, 12.6508, 17, "Europe/Copenhagen"),
    ("ARN", "ESSA", "Stockholm Arlanda", "Stockholm", "Sweden", "SE", 59.6519, 17.9186, 137, "Europe/Stockholm"),
    ("OSL", "ENGM", "Oslo Gardermoen", "Oslo", "Norway", "NO", 60.1939, 11.1004, 681, "Europe/Oslo"),
    ("HEL", "EFHK", "Helsinki Vantaa", "Helsinki", "Finland", "FI", 60.3172, 24.9633, 179, "Europe/Helsinki"),
    ("IST", "LTFM", "Istanbul Airport", "Istanbul", "Turkey", "TR", 41.2753, 28.7519, 325, "Europe/Istanbul"),
    ("ATH", "LGAV", "Athens Intl", "Athens", "Greece", "GR", 37.9364, 23.9445, 308, "Europe/Athens"),
    ("WAW", "EPWA", "Warsaw Chopin", "Warsaw", "Poland", "PL", 52.1657, 20.9671, 362, "Europe/Warsaw"),
    ("PRG", "LKPR", "Vaclav Havel Prague", "Prague", "Czechia", "CZ", 50.1008, 14.2600, 1247, "Europe/Prague"),
    ("BUD", "LHBP", "Budapest Ferenc Liszt", "Budapest", "Hungary", "HU", 47.4369, 19.2556, 495, "Europe/Budapest"),
    # Asia-Pacific
    ("SIN", "WSSS", "Singapore Changi", "Singapore", "Singapore", "SG", 1.3644, 103.9915, 22, "Asia/Singapore"),
    ("BKK", "VTBS", "Suvarnabhumi Airport", "Bangkok", "Thailand", "TH", 13.6900, 100.7501, 5, "Asia/Bangkok"),
    ("DMK", "VTBD", "Don Mueang Intl", "Bangkok", "Thailand", "TH", 13.9126, 100.6068, 9, "Asia/Bangkok"),
    ("HKT", "VTSP", "Phuket Intl", "Phuket", "Thailand", "TH", 8.1132, 98.3169, 82, "Asia/Bangkok"),
    ("KUL", "WMKK", "Kuala Lumpur Intl", "Kuala Lumpur", "Malaysia", "MY", 2.7456, 101.7099, 69, "Asia/Kuala_Lumpur"),
    ("CGK", "WIII", "Soekarno-Hatta Intl", "Jakarta", "Indonesia", "ID", -6.1256, 106.6559, 34, "Asia/Jakarta"),
    ("DPS", "WADD", "Ngurah Rai Intl", "Denpasar", "Indonesia", "ID", -8.7482, 115.1672, 14, "Asia/Makassar"),
    ("MNL", "RPLL", "Ninoy Aquino Intl", "Manila", "Philippines", "PH", 14.5086, 121.0198, 75, "Asia/Manila"),
    ("HKG", "VHHH", "Hong Kong Intl", "Hong Kong", "Hong Kong", "HK", 22.3080, 113.9185, 28, "Asia/Hong_Kong"),
    ("TPE", "RCTP", "Taiwan Taoyuan Intl", "Taipei", "Taiwan", "TW", 25.0777, 121.2328, 106, "Asia/Taipei"),
    ("PEK", "ZBAA", "Beijing Capital Intl", "Beijing", "China", "CN", 40.0799, 116.6031, 116, "Asia/Shanghai"),
    ("PVG", "ZSPD", "Shanghai Pudong Intl", "Shanghai", "China", "CN", 31.1443, 121.8083, 13, "Asia/Shanghai"),
    ("CAN", "ZGGG", "Guangzhou Baiyun Intl", "Guangzhou", "China", "CN", 23.3924, 113.2988, 50, "Asia/Shanghai"),
    ("ICN", "RKSI", "Incheon Intl", "Seoul", "South Korea", "KR", 37.4602, 126.4407, 23, "Asia/Seoul"),
    ("HND", "RJTT", "Tokyo Haneda", "Tokyo", "Japan", "JP", 35.5494, 139.7798, 35, "Asia/Tokyo"),
    ("NRT", "RJAA", "Tokyo Narita", "Tokyo", "Japan", "JP", 35.7720, 140.3929, 141, "Asia/Tokyo"),
    ("KIX", "RJBB", "Kansai Intl", "Osaka", "Japan", "JP", 34.4347, 135.2440, 26, "Asia/Tokyo"),
    ("SGN", "VVTS", "Tan Son Nhat Intl", "Ho Chi Minh City", "Vietnam", "VN", 10.8188, 106.6519, 33, "Asia/Ho_Chi_Minh"),
    ("HAN", "VVNB", "Noi Bai Intl", "Hanoi", "Vietnam", "VN", 21.2212, 105.8072, 39, "Asia/Ho_Chi_Minh"),
    ("CMB", "VCBI", "Bandaranaike Intl", "Colombo", "Sri Lanka", "LK", 7.1808, 79.8841, 30, "Asia/Colombo"),
    ("MLE", "VRMM", "Velana Intl", "Male", "Maldives", "MV", 4.1918, 73.5291, 6, "Indian/Maldives"),
    ("KTM", "VNKT", "Tribhuvan Intl", "Kathmandu", "Nepal", "NP", 27.6966, 85.3591, 4390, "Asia/Kathmandu"),
    ("DAC", "VGHS", "Hazrat Shahjalal Intl", "Dhaka", "Bangladesh", "BD", 23.8433, 90.3978, 30, "Asia/Dhaka"),
    ("SYD", "YSSY", "Sydney Kingsford Smith", "Sydney", "Australia", "AU", -33.9399, 151.1753, 21, "Australia/Sydney"),
    ("MEL", "YMML", "Melbourne Tullamarine", "Melbourne", "Australia", "AU", -37.6690, 144.8410, 434, "Australia/Melbourne"),
    ("BNE", "YBBN", "Brisbane Airport", "Brisbane", "Australia", "AU", -27.3842, 153.1175, 13, "Australia/Brisbane"),
    ("PER", "YPPH", "Perth Airport", "Perth", "Australia", "AU", -31.9403, 115.9672, 67, "Australia/Perth"),
    ("AKL", "NZAA", "Auckland Airport", "Auckland", "New Zealand", "NZ", -37.0082, 174.7850, 23, "Pacific/Auckland"),
    # North & South America
    ("JFK", "KJFK", "John F. Kennedy Intl", "New York", "United States", "US", 40.6413, -73.7781, 13, "America/New_York"),
    ("EWR", "KEWR", "Newark Liberty Intl", "Newark", "United States", "US", 40.6895, -74.1745, 18, "America/New_York"),
    ("LGA", "KLGA", "LaGuardia Airport", "New York", "United States", "US", 40.7769, -73.8740, 21, "America/New_York"),
    ("BOS", "KBOS", "Boston Logan Intl", "Boston", "United States", "US", 42.3656, -71.0096, 20, "America/New_York"),
    ("IAD", "KIAD", "Washington Dulles Intl", "Washington", "United States", "US", 38.9531, -77.4565, 312, "America/New_York"),
    ("ORD", "KORD", "Chicago O'Hare Intl", "Chicago", "United States", "US", 41.9742, -87.9073, 672, "America/Chicago"),
    ("ATL", "KATL", "Hartsfield-Jackson Atlanta", "Atlanta", "United States", "US", 33.6407, -84.4277, 1026, "America/New_York"),
    ("MIA", "KMIA", "Miami Intl", "Miami", "United States", "US", 25.7959, -80.2870, 8, "America/New_York"),
    ("DFW", "KDFW", "Dallas Fort Worth Intl", "Dallas", "United States", "US", 32.8998, -97.0403, 607, "America/Chicago"),
    ("IAH", "KIAH", "George Bush Intercontinental", "Houston", "United States", "US", 29.9902, -95.3368, 97, "America/Chicago"),
    ("DEN", "KDEN", "Denver Intl", "Denver", "United States", "US", 39.8561, -104.6737, 5431, "America/Denver"),
    ("LAX", "KLAX", "Los Angeles Intl", "Los Angeles", "United States", "US", 33.9416, -118.4085, 125, "America/Los_Angeles"),
    ("SFO", "KSFO", "San Francisco Intl", "San Francisco", "United States", "US", 37.6213, -122.3790, 13, "America/Los_Angeles"),
    ("SEA", "KSEA", "Seattle-Tacoma Intl", "Seattle", "United States", "US", 47.4502, -122.3088, 433, "America/Los_Angeles"),
    ("LAS", "KLAS", "Harry Reid Intl", "Las Vegas", "United States", "US", 36.0840, -115.1537, 2181, "America/Los_Angeles"),
    ("YYZ", "CYYZ", "Toronto Pearson Intl", "Toronto", "Canada", "CA", 43.6777, -79.6248, 569, "America/Toronto"),
    ("YVR", "CYVR", "Vancouver Intl", "Vancouver", "Canada", "CA", 49.1967, -123.1815, 14, "America/Vancouver"),
    ("YUL", "CYUL", "Montreal-Trudeau Intl", "Montreal", "Canada", "CA", 45.4706, -73.7408, 118, "America/Toronto"),
    ("MEX", "MMMX", "Benito Juarez Intl", "Mexico City", "Mexico", "MX", 19.4361, -99.0719, 7316, "America/Mexico_City"),
    ("GRU", "SBGR", "Sao Paulo Guarulhos", "Sao Paulo", "Brazil", "BR", -23.4356, -46.4731, 2459, "America/Sao_Paulo"),
    ("EZE", "SAEZ", "Ministro Pistarini", "Buenos Aires", "Argentina", "AR", -34.8222, -58.5358, 67, "America/Argentina/Buenos_Aires"),
    ("BOG", "SKBO", "El Dorado Intl", "Bogota", "Colombia", "CO", 4.7016, -74.1469, 8361, "America/Bogota"),
    # Africa
    ("CAI", "HECA", "Cairo Intl", "Cairo", "Egypt", "EG", 30.1219, 31.4056, 382, "Africa/Cairo"),
    ("JNB", "FAOR", "O. R. Tambo Intl", "Johannesburg", "South Africa", "ZA", -26.1392, 28.2460, 5558, "Africa/Johannesburg"),
    ("CPT", "FACT", "Cape Town Intl", "Cape Town", "South Africa", "ZA", -33.9715, 18.6021, 151, "Africa/Johannesburg"),
    ("ADD", "HAAB", "Addis Ababa Bole Intl", "Addis Ababa", "Ethiopia", "ET", 8.9779, 38.7993, 7625, "Africa/Addis_Ababa"),
    ("NBO", "HKJK", "Jomo Kenyatta Intl", "Nairobi", "Kenya", "KE", -1.3192, 36.9278, 5330, "Africa/Nairobi"),
    ("CMN", "GMMN", "Mohammed V Intl", "Casablanca", "Morocco", "MA", 33.3675, -7.5899, 656, "Africa/Casablanca"),
    ("LOS", "DNMM", "Murtala Muhammed Intl", "Lagos", "Nigeria", "NG", 6.5774, 3.3212, 135, "Africa/Lagos"),
    ("MRU", "FIMP", "Sir Seewoosagur Ramgoolam", "Mauritius", "Mauritius", "MU", -20.4302, 57.6836, 186, "Indian/Mauritius"),
]

AIRLINES: list[tuple[str, str, str, str, str, str, str]] = [
    # (iata, icao, name, callsign, country, prefix, alliance)
    ("AI", "AIC", "Air India", "AIRINDIA", "India", "098", "STAR ALLIANCE"),
    ("6E", "IGO", "IndiGo", "IFLY", "India", "312", ""),
    ("IX", "AXB", "Air India Express", "EXPRESS INDIA", "India", "117", ""),
    ("SG", "SEJ", "SpiceJet", "SPICEJET", "India", "775", ""),
    ("QP", "AKJ", "Akasa Air", "AKASA AIR", "India", "416", ""),
    ("EK", "UAE", "Emirates", "EMIRATES", "United Arab Emirates", "176", ""),
    ("EY", "ETD", "Etihad Airways", "ETIHAD", "United Arab Emirates", "607", ""),
    ("FZ", "FDB", "flydubai", "SKYDUBAI", "United Arab Emirates", "141", ""),
    ("G9", "ABY", "Air Arabia", "ARABIA", "United Arab Emirates", "514", ""),
    ("QR", "QTR", "Qatar Airways", "QATARI", "Qatar", "157", "ONEWORLD"),
    ("WY", "OMA", "Oman Air", "OMAN AIR", "Oman", "910", "ONEWORLD"),
    ("GF", "GFA", "Gulf Air", "GULF AIR", "Bahrain", "072", ""),
    ("KU", "KAC", "Kuwait Airways", "KUWAITI", "Kuwait", "229", ""),
    ("SV", "SVA", "Saudia", "SAUDIA", "Saudi Arabia", "065", "SKYTEAM"),
    ("RJ", "RJA", "Royal Jordanian", "JORDANIAN", "Jordan", "512", "ONEWORLD"),
    ("BA", "BAW", "British Airways", "SPEEDBIRD", "United Kingdom", "125", "ONEWORLD"),
    ("VS", "VIR", "Virgin Atlantic", "VIRGIN", "United Kingdom", "932", "SKYTEAM"),
    ("LH", "DLH", "Lufthansa", "LUFTHANSA", "Germany", "220", "STAR ALLIANCE"),
    ("AF", "AFR", "Air France", "AIRFRANS", "France", "057", "SKYTEAM"),
    ("KL", "KLM", "KLM Royal Dutch Airlines", "KLM", "Netherlands", "074", "SKYTEAM"),
    ("LX", "SWR", "Swiss International Air Lines", "SWISS", "Switzerland", "724", "STAR ALLIANCE"),
    ("OS", "AUA", "Austrian Airlines", "AUSTRIAN", "Austria", "257", "STAR ALLIANCE"),
    ("AZ", "ITY", "ITA Airways", "ITARROW", "Italy", "055", "SKYTEAM"),
    ("IB", "IBE", "Iberia", "IBERIA", "Spain", "075", "ONEWORLD"),
    ("TP", "TAP", "TAP Air Portugal", "AIR PORTUGAL", "Portugal", "047", "STAR ALLIANCE"),
    ("EI", "EIN", "Aer Lingus", "SHAMROCK", "Ireland", "053", ""),
    ("SK", "SAS", "Scandinavian Airlines", "SCANDINAVIAN", "Sweden", "117", "SKYTEAM"),
    ("AY", "FIN", "Finnair", "FINNAIR", "Finland", "105", "ONEWORLD"),
    ("TK", "THY", "Turkish Airlines", "TURKISH", "Turkey", "235", "STAR ALLIANCE"),
    ("LO", "LOT", "LOT Polish Airlines", "LOT", "Poland", "080", "STAR ALLIANCE"),
    ("FR", "RYR", "Ryanair", "RYANAIR", "Ireland", "224", ""),
    ("U2", "EZY", "easyJet", "EASY", "United Kingdom", "888", ""),
    ("SQ", "SIA", "Singapore Airlines", "SINGAPORE", "Singapore", "618", "STAR ALLIANCE"),
    ("TG", "THA", "Thai Airways", "THAI", "Thailand", "217", "STAR ALLIANCE"),
    ("MH", "MAS", "Malaysia Airlines", "MALAYSIAN", "Malaysia", "232", "ONEWORLD"),
    ("GA", "GIA", "Garuda Indonesia", "INDONESIA", "Indonesia", "126", "SKYTEAM"),
    ("CX", "CPA", "Cathay Pacific", "CATHAY", "Hong Kong", "160", "ONEWORLD"),
    ("BR", "EVA", "EVA Air", "EVA", "Taiwan", "695", "STAR ALLIANCE"),
    ("CI", "CAL", "China Airlines", "DYNASTY", "Taiwan", "297", "SKYTEAM"),
    ("CA", "CCA", "Air China", "AIR CHINA", "China", "999", "STAR ALLIANCE"),
    ("MU", "CES", "China Eastern", "CHINA EASTERN", "China", "781", "SKYTEAM"),
    ("KE", "KAL", "Korean Air", "KOREANAIR", "South Korea", "180", "SKYTEAM"),
    ("OZ", "AAR", "Asiana Airlines", "ASIANA", "South Korea", "988", "STAR ALLIANCE"),
    ("NH", "ANA", "All Nippon Airways", "ALL NIPPON", "Japan", "205", "STAR ALLIANCE"),
    ("JL", "JAL", "Japan Airlines", "JAPANAIR", "Japan", "131", "ONEWORLD"),
    ("VN", "HVN", "Vietnam Airlines", "VIETNAM AIRLINES", "Vietnam", "738", "SKYTEAM"),
    ("UL", "ALK", "SriLankan Airlines", "SRILANKAN", "Sri Lanka", "603", "ONEWORLD"),
    ("QF", "QFA", "Qantas", "QANTAS", "Australia", "081", "ONEWORLD"),
    ("VA", "VOZ", "Virgin Australia", "VELOCITY", "Australia", "795", ""),
    ("NZ", "ANZ", "Air New Zealand", "NEW ZEALAND", "New Zealand", "086", "STAR ALLIANCE"),
    ("AA", "AAL", "American Airlines", "AMERICAN", "United States", "001", "ONEWORLD"),
    ("UA", "UAL", "United Airlines", "UNITED", "United States", "016", "STAR ALLIANCE"),
    ("DL", "DAL", "Delta Air Lines", "DELTA", "United States", "006", "SKYTEAM"),
    ("B6", "JBU", "JetBlue Airways", "JETBLUE", "United States", "279", ""),
    ("WN", "SWA", "Southwest Airlines", "SOUTHWEST", "United States", "526", ""),
    ("AS", "ASA", "Alaska Airlines", "ALASKA", "United States", "027", "ONEWORLD"),
    ("AC", "ACA", "Air Canada", "AIR CANADA", "Canada", "014", "STAR ALLIANCE"),
    ("AM", "AMX", "Aeromexico", "AEROMEXICO", "Mexico", "139", "SKYTEAM"),
    ("LA", "LAN", "LATAM Airlines", "LAN", "Chile", "045", ""),
    ("ET", "ETH", "Ethiopian Airlines", "ETHIOPIAN", "Ethiopia", "071", "STAR ALLIANCE"),
    ("SA", "SAA", "South African Airways", "SPRINGBOK", "South Africa", "083", "STAR ALLIANCE"),
    ("MS", "MSR", "EgyptAir", "EGYPTAIR", "Egypt", "077", "STAR ALLIANCE"),
    ("KQ", "KQA", "Kenya Airways", "KENYA", "Kenya", "706", "SKYTEAM"),
    ("AT", "RAM", "Royal Air Maroc", "ROYALAIR MAROC", "Morocco", "147", "ONEWORLD"),
]

COUNTRIES: list[tuple[str, str, str, str]] = [
    ("IN", "India", "INR", "South Asia"),
    ("AE", "United Arab Emirates", "AED", "Middle East"),
    ("QA", "Qatar", "QAR", "Middle East"),
    ("OM", "Oman", "OMR", "Middle East"),
    ("BH", "Bahrain", "BHD", "Middle East"),
    ("KW", "Kuwait", "KWD", "Middle East"),
    ("SA", "Saudi Arabia", "SAR", "Middle East"),
    ("GB", "United Kingdom", "GBP", "Europe"),
    ("FR", "France", "EUR", "Europe"),
    ("DE", "Germany", "EUR", "Europe"),
    ("NL", "Netherlands", "EUR", "Europe"),
    ("CH", "Switzerland", "CHF", "Europe"),
    ("AT", "Austria", "EUR", "Europe"),
    ("IT", "Italy", "EUR", "Europe"),
    ("ES", "Spain", "EUR", "Europe"),
    ("PT", "Portugal", "EUR", "Europe"),
    ("IE", "Ireland", "EUR", "Europe"),
    ("BE", "Belgium", "EUR", "Europe"),
    ("DK", "Denmark", "DKK", "Europe"),
    ("SE", "Sweden", "SEK", "Europe"),
    ("NO", "Norway", "NOK", "Europe"),
    ("FI", "Finland", "EUR", "Europe"),
    ("TR", "Turkey", "TRY", "Europe/Middle East"),
    ("GR", "Greece", "EUR", "Europe"),
    ("PL", "Poland", "PLN", "Europe"),
    ("CZ", "Czechia", "CZK", "Europe"),
    ("HU", "Hungary", "HUF", "Europe"),
    ("SG", "Singapore", "SGD", "Southeast Asia"),
    ("TH", "Thailand", "THB", "Southeast Asia"),
    ("MY", "Malaysia", "MYR", "Southeast Asia"),
    ("ID", "Indonesia", "IDR", "Southeast Asia"),
    ("PH", "Philippines", "PHP", "Southeast Asia"),
    ("HK", "Hong Kong", "HKD", "East Asia"),
    ("TW", "Taiwan", "TWD", "East Asia"),
    ("CN", "China", "CNY", "East Asia"),
    ("KR", "South Korea", "KRW", "East Asia"),
    ("JP", "Japan", "JPY", "East Asia"),
    ("VN", "Vietnam", "VND", "Southeast Asia"),
    ("LK", "Sri Lanka", "LKR", "South Asia"),
    ("MV", "Maldives", "MVR", "South Asia"),
    ("NP", "Nepal", "NPR", "South Asia"),
    ("BD", "Bangladesh", "BDT", "South Asia"),
    ("AU", "Australia", "AUD", "Oceania"),
    ("NZ", "New Zealand", "NZD", "Oceania"),
    ("US", "United States", "USD", "North America"),
    ("CA", "Canada", "CAD", "North America"),
    ("MX", "Mexico", "MXN", "North America"),
    ("BR", "Brazil", "BRL", "South America"),
    ("AR", "Argentina", "ARS", "South America"),
    ("CO", "Colombia", "COP", "South America"),
    ("EG", "Egypt", "EGP", "Africa"),
    ("ZA", "South Africa", "ZAR", "Africa"),
    ("ET", "Ethiopia", "ETB", "Africa"),
    ("KE", "Kenya", "KES", "Africa"),
    ("MA", "Morocco", "MAD", "Africa"),
    ("NG", "Nigeria", "NGN", "Africa"),
    ("MU", "Mauritius", "MUR", "Africa"),
    ("JO", "Jordan", "JOD", "Middle East"),
    ("IL", "Israel", "ILS", "Middle East"),
]

US_STATES: list[tuple[str, str]] = [
    ("CA", "California"), ("NY", "New York"), ("TX", "Texas"), ("FL", "Florida"),
    ("IL", "Illinois"), ("GA", "Georgia"), ("WA", "Washington"), ("MA", "Massachusetts"),
    ("CO", "Colorado"), ("NV", "Nevada"), ("NJ", "New Jersey"), ("VA", "Virginia"),
    ("PA", "Pennsylvania"), ("OH", "Ohio"), ("MI", "Michigan"), ("NC", "North Carolina"),
    ("AZ", "Arizona"), ("MN", "Minnesota"), ("OR", "Oregon"), ("DC", "District of Columbia"),
    ("HI", "Hawaii"), ("AK", "Alaska"), ("MD", "Maryland"), ("UT", "Utah"),
]

AIRCRAFT: list[tuple[str, str, str, str, int, str, str, int]] = [
    ("320", "A320", "Airbus A320", "Airbus", 180, "C12Y168", "ABC-DEF", 6100),
    ("32N", "A20N", "Airbus A320neo", "Airbus", 186, "C12Y174", "ABC-DEF", 6300),
    ("321", "A321", "Airbus A321", "Airbus", 220, "C16Y204", "ABC-DEF", 5950),
    ("32Q", "A21N", "Airbus A321neo", "Airbus", 232, "C16Y216", "ABC-DEF", 7400),
    ("319", "A319", "Airbus A319", "Airbus", 144, "C12Y132", "ABC-DEF", 6950),
    ("332", "A332", "Airbus A330-200", "Airbus", 268, "C28Y240", "AB-DEFG-HK", 13450),
    ("333", "A333", "Airbus A330-300", "Airbus", 300, "C30Y270", "AB-DEFG-HK", 11750),
    ("339", "A339", "Airbus A330-900neo", "Airbus", 304, "C28W21Y255", "AB-DEFG-HK", 13334),
    ("359", "A359", "Airbus A350-900", "Airbus", 325, "C42W24Y259", "ABC-DEF-GHK", 15000),
    ("351", "A35K", "Airbus A350-1000", "Airbus", 366, "C46W42Y278", "ABC-DEF-GHK", 16100),
    ("388", "A388", "Airbus A380-800", "Airbus", 517, "F14C76Y427", "ABC-DEFG-HJK", 14800),
    ("738", "B738", "Boeing 737-800", "Boeing", 186, "C12Y174", "ABC-DEF", 5436),
    ("7M8", "B38M", "Boeing 737 MAX 8", "Boeing", 189, "C12Y177", "ABC-DEF", 6570),
    ("7M9", "B39M", "Boeing 737 MAX 9", "Boeing", 204, "C16Y188", "ABC-DEF", 6570),
    ("752", "B752", "Boeing 757-200", "Boeing", 200, "C16Y184", "ABC-DEF", 7250),
    ("763", "B763", "Boeing 767-300ER", "Boeing", 240, "C30Y210", "AB-DEF-GH", 11070),
    ("772", "B772", "Boeing 777-200ER", "Boeing", 305, "C40Y265", "ABC-DEF-GHK", 13084),
    ("77L", "B77L", "Boeing 777-200LR", "Boeing", 288, "F8C35Y245", "ABC-DEFG-HJK", 15843),
    ("77W", "B77W", "Boeing 777-300ER", "Boeing", 354, "F8C42Y304", "ABC-DEFG-HJK", 13649),
    ("788", "B788", "Boeing 787-8 Dreamliner", "Boeing", 256, "C18Y238", "ABC-DEF-GHK", 13620),
    ("789", "B789", "Boeing 787-9 Dreamliner", "Boeing", 296, "C30W28Y238", "ABC-DEF-GHK", 14140),
    ("781", "B78X", "Boeing 787-10 Dreamliner", "Boeing", 337, "C36W21Y280", "ABC-DEF-GHK", 11750),
    ("AT7", "AT76", "ATR 72-600", "ATR", 72, "Y72", "AB-CD", 1528),
    ("DH4", "DH8D", "Dash 8 Q400", "De Havilland", 78, "Y78", "AB-CD", 2040),
    ("E90", "E190", "Embraer E190", "Embraer", 104, "C10Y94", "AB-CD", 4537),
    ("223", "BCS3", "Airbus A220-300", "Airbus", 140, "C12Y128", "AB-CDE", 6297),
    ("CR9", "CRJ9", "Bombardier CRJ-900", "Bombardier", 76, "C12Y64", "AB-CD", 2876),
    ("748", "B748", "Boeing 747-8I", "Boeing", 410, "F8C80W32Y290", "ABC-DEFG-HJK", 14320),
]

CURRENCY_RATES: list[tuple[str, str, float]] = [
    ("USD", "US Dollar", 1.0),
    ("INR", "Indian Rupee", 84.50),
    ("EUR", "Euro", 0.92),
    ("GBP", "British Pound", 0.79),
    ("AED", "UAE Dirham", 3.6725),
    ("QAR", "Qatari Riyal", 3.64),
    ("SAR", "Saudi Riyal", 3.75),
    ("SGD", "Singapore Dollar", 1.34),
    ("THB", "Thai Baht", 34.80),
    ("MYR", "Malaysian Ringgit", 4.46),
    ("JPY", "Japanese Yen", 154.0),
    ("KRW", "South Korean Won", 1390.0),
    ("CNY", "Chinese Yuan", 7.24),
    ("HKD", "Hong Kong Dollar", 7.78),
    ("AUD", "Australian Dollar", 1.54),
    ("NZD", "New Zealand Dollar", 1.69),
    ("CAD", "Canadian Dollar", 1.40),
    ("CHF", "Swiss Franc", 0.88),
    ("TRY", "Turkish Lira", 34.60),
    ("ZAR", "South African Rand", 18.10),
    ("LKR", "Sri Lankan Rupee", 293.0),
    ("BDT", "Bangladeshi Taka", 119.5),
    ("NPR", "Nepalese Rupee", 135.2),
]

MCT_RULES: list[tuple[str, str, str, str, str, int]] = [
    ("DEL", "D", "D", "**", "**", 45),
    ("DEL", "D", "I", "**", "**", 120),
    ("DEL", "I", "D", "**", "**", 120),
    ("DEL", "I", "I", "**", "**", 90),
    ("BOM", "D", "D", "**", "**", 45),
    ("BOM", "D", "I", "**", "**", 120),
    ("BOM", "I", "I", "**", "**", 90),
    ("DXB", "I", "I", "EK", "EK", 60),
    ("DXB", "I", "I", "**", "**", 90),
    ("AUH", "I", "I", "EY", "EY", 60),
    ("AUH", "I", "I", "**", "**", 90),
    ("DOH", "I", "I", "QR", "QR", 45),
    ("DOH", "I", "I", "**", "**", 75),
    ("LHR", "D", "D", "**", "**", 60),
    ("LHR", "D", "I", "BA", "BA", 60),
    ("LHR", "I", "I", "BA", "BA", 60),
    ("LHR", "I", "I", "**", "**", 90),
    ("CDG", "I", "I", "AF", "AF", 60),
    ("CDG", "I", "I", "**", "**", 90),
    ("FRA", "I", "I", "LH", "LH", 45),
    ("FRA", "I", "I", "**", "**", 75),
    ("AMS", "I", "I", "KL", "KL", 50),
    ("SIN", "I", "I", "SQ", "SQ", 50),
    ("SIN", "I", "I", "**", "**", 60),
    ("IST", "I", "I", "TK", "TK", 60),
    ("JFK", "D", "I", "**", "**", 60),
    ("JFK", "I", "D", "**", "**", 90),
    ("JFK", "I", "I", "**", "**", 105),
    ("HKG", "I", "I", "CX", "CX", 50),
    ("HND", "I", "I", "**", "**", 90),
]

TIMATIC_RULES: list[tuple[str, str, str, str, str, str, str]] = [
    ("IN", "India", "Passport valid >= 6 months", "e-Visa or regular visa required for most foreign nationals", "Yellow fever cert if arriving from endemic zone", "INR (restricted import/export)", "SIM reference only - verify live TIMATIC"),
    ("AE", "United Arab Emirates", "Passport valid >= 6 months", "Visa on arrival for eligible passports; pre-arranged visa otherwise", "No mandatory vaccinations", "AED", "SIM reference only - verify live TIMATIC"),
    ("GB", "United Kingdom", "Valid passport for duration of stay", "UK ETA or Standard Visitor Visa required depending on nationality", "No mandatory vaccinations", "GBP", "SIM reference only - verify live TIMATIC"),
    ("US", "United States", "Valid passport (>= 6 months unless exempt)", "ESTA (VWP) or B1/B2 visa required", "No mandatory vaccinations", "USD", "SIM reference only - verify live TIMATIC"),
    ("SG", "Singapore", "Passport valid >= 6 months", "SG Arrival Card required within 3 days; visa by nationality", "Yellow fever cert if from endemic area", "SGD", "SIM reference only - verify live TIMATIC"),
    ("TH", "Thailand", "Passport valid >= 6 months", "Visa exempt / e-VOA / tourist visa depending on nationality", "Yellow fever cert if from endemic area", "THB", "SIM reference only - verify live TIMATIC"),
    ("FR", "France", "Passport valid >= 3 months beyond stay, issued < 10 yrs", "Schengen short-stay visa required unless exempt", "No mandatory vaccinations", "EUR", "SIM reference only - verify live TIMATIC"),
    ("DE", "Germany", "Passport valid >= 3 months beyond stay, issued < 10 yrs", "Schengen short-stay visa required unless exempt", "No mandatory vaccinations", "EUR", "SIM reference only - verify live TIMATIC"),
    ("JP", "Japan", "Valid passport for duration of stay", "Visa exempt for selected passports; eVisa/consular visa otherwise", "No mandatory vaccinations", "JPY", "SIM reference only - verify live TIMATIC"),
    ("AU", "Australia", "Valid passport", "ETA / eVisitor / Visitor visa (subclass 600) required", "Yellow fever cert if from endemic area", "AUD", "SIM reference only - verify live TIMATIC"),
    ("QA", "Qatar", "Passport valid >= 6 months", "Visa-free entry / Hayya e-visa depending on nationality", "No mandatory vaccinations", "QAR", "SIM reference only - verify live TIMATIC"),
]

DEFAULT_QUEUES: list[tuple[int, int, str]] = [
    (0, 0, "GENERAL"),
    (1, 0, "CONFIRMATION"),
    (2, 0, "CONFIRMATION - WAITLIST"),
    (7, 0, "SCHEDULE CHANGE"),
    (8, 0, "TICKETING"),
    (8, 1, "TICKETING TIME LIMIT"),
    (9, 0, "HK/HX/UN CANCELLATIONS"),
    (12, 0, "EXPIRED TIME LIMIT"),
    (20, 0, "SPECIAL REQUESTS / SSR"),
    (30, 0, "WAITLIST CLEARANCE"),
    (50, 0, "CORPORATE / VIP"),
    (97, 0, "MESSAGE QUEUE"),
]

# Curated realistic routes (airline, flight_num, orig, dest, dep_hhmm, arr_hhmm, day_off, equip, ot, dt)
CURATED_SCHEDULES: list[tuple[str, str, str, str, str, str, int, str, str, str]] = [
    # DEL <-> BOM
    ("AI", "865", "DEL", "BOM", "0600", "0815", 0, "32N", "3", "2"),
    ("AI", "805", "DEL", "BOM", "2000", "2215", 0, "359", "3", "2"),
    ("6E", "2011", "DEL", "BOM", "0715", "0930", 0, "32Q", "2", "2"),
    ("6E", "2134", "DEL", "BOM", "1430", "1640", 0, "32N", "1", "2"),
    ("6E", "6814", "DEL", "BOM", "1845", "2055", 0, "321", "3", "2"),
    ("QP", "1121", "DEL", "BOM", "1105", "1315", 0, "7M8", "2", "2"),
    ("AI", "866", "BOM", "DEL", "0910", "1125", 0, "32N", "2", "3"),
    ("AI", "806", "BOM", "DEL", "0630", "0845", 0, "359", "2", "3"),
    ("6E", "2012", "BOM", "DEL", "1030", "1245", 0, "32Q", "2", "2"),
    ("6E", "6815", "BOM", "DEL", "1730", "1945", 0, "321", "2", "3"),
    # DEL <-> DXB / AUH / DOH
    ("EK", "511", "DEL", "DXB", "0415", "0640", 0, "77W", "3", "3"),
    ("EK", "513", "DEL", "DXB", "0930", "1155", 0, "77W", "3", "3"),
    ("EK", "515", "DEL", "DXB", "2055", "2320", 0, "77W", "3", "3"),
    ("AI", "995", "DEL", "DXB", "2040", "2310", 0, "788", "3", "1"),
    ("6E", "1463", "DEL", "DXB", "1610", "1835", 0, "32Q", "3", "1"),
    ("FZ", "442", "DEL", "DXB", "0255", "0525", 0, "7M8", "3", "2"),
    ("EK", "510", "DXB", "DEL", "2205", "0300", 1, "77W", "3", "3"),
    ("EK", "512", "DXB", "DEL", "0345", "0840", 0, "77W", "3", "3"),
    ("AI", "996", "DXB", "DEL", "0020", "0515", 0, "788", "1", "3"),
    ("EY", "211", "DEL", "AUH", "0905", "1135", 0, "32Q", "3", "A"),
    ("EY", "212", "AUH", "DEL", "0245", "0745", 0, "32Q", "A", "3"),
    ("QR", "579", "DEL", "DOH", "0340", "0545", 0, "788", "3", ""),
    ("QR", "571", "DEL", "DOH", "0955", "1155", 0, "77W", "3", ""),
    ("QR", "578", "DOH", "DEL", "2010", "0220", 1, "788", "", "3"),
    # DEL <-> LHR / CDG / FRA / AMS
    ("AI", "111", "DEL", "LHR", "0630", "1115", 0, "788", "3", "2"),
    ("AI", "161", "DEL", "LHR", "1345", "1835", 0, "77W", "3", "2"),
    ("BA", "142", "DEL", "LHR", "0335", "0825", 0, "789", "3", "5"),
    ("BA", "256", "DEL", "LHR", "1050", "1535", 0, "789", "3", "5"),
    ("VS", "301", "DEL", "LHR", "0220", "0710", 0, "789", "3", "3"),
    ("AI", "112", "LHR", "DEL", "1315", "0255", 1, "788", "2", "3"),
    ("BA", "143", "LHR", "DEL", "1150", "0135", 1, "789", "5", "3"),
    ("BA", "257", "LHR", "DEL", "1855", "0840", 1, "789", "5", "3"),
    ("AF", "225", "DEL", "CDG", "0155", "0730", 0, "359", "3", "2E"),
    ("AI", "143", "DEL", "CDG", "1320", "1855", 0, "788", "3", "2C"),
    ("AF", "226", "CDG", "DEL", "1135", "0015", 1, "359", "2E", "3"),
    ("LH", "761", "DEL", "FRA", "0310", "0755", 0, "748", "3", "1"),
    ("AI", "121", "DEL", "FRA", "1415", "1905", 0, "788", "3", "1"),
    ("LH", "760", "FRA", "DEL", "1310", "0110", 1, "748", "1", "3"),
    ("KL", "872", "DEL", "AMS", "0320", "0835", 0, "789", "3", ""),
    ("KL", "871", "AMS", "DEL", "1225", "0040", 1, "789", "", "3"),
    # DEL <-> SIN / BKK / HKG / HND / JFK / SFO
    ("SQ", "403", "DEL", "SIN", "2150", "0610", 1, "359", "3", "3"),
    ("AI", "380", "DEL", "SIN", "2300", "0725", 1, "788", "3", "2"),
    ("SQ", "402", "SIN", "DEL", "0235", "0550", 0, "359", "3", "3"),
    ("TG", "316", "DEL", "BKK", "2330", "0525", 1, "359", "3", ""),
    ("AI", "332", "DEL", "BKK", "1355", "1950", 0, "32N", "3", ""),
    ("6E", "1053", "DEL", "BKK", "0720", "1310", 0, "32N", "3", ""),
    ("TG", "315", "BKK", "DEL", "1755", "2050", 0, "359", "", "3"),
    ("CX", "694", "DEL", "HKG", "2340", "0715", 1, "333", "3", "1"),
    ("AI", "306", "DEL", "HND", "2115", "0840", 1, "788", "3", "3"),
    ("JL", "30", "DEL", "HND", "2035", "0755", 1, "789", "3", "3"),
    ("AI", "101", "DEL", "JFK", "0155", "0730", 0, "77L", "3", "4"),
    ("AA", "293", "DEL", "JFK", "2355", "0630", 1, "789", "3", "8"),
    ("AI", "102", "JFK", "DEL", "1215", "1210", 1, "77L", "4", "3"),
    ("AI", "173", "DEL", "SFO", "0400", "0700", 0, "77L", "3", "I"),
    # BOM <-> DXB / LHR / SIN / JFK / BLR / MAA
    ("EK", "501", "BOM", "DXB", "0430", "0615", 0, "388", "2", "3"),
    ("EK", "507", "BOM", "DXB", "1530", "1715", 0, "77W", "2", "3"),
    ("AI", "983", "BOM", "DXB", "1945", "2135", 0, "32N", "2", "1"),
    ("EK", "500", "DXB", "BOM", "2115", "0150", 1, "388", "3", "2"),
    ("EK", "506", "DXB", "BOM", "0955", "1430", 0, "77W", "3", "2"),
    ("BA", "198", "BOM", "LHR", "1305", "1815", 0, "772", "2", "5"),
    ("AI", "131", "BOM", "LHR", "0645", "1150", 0, "788", "2", "2"),
    ("VS", "355", "BOM", "LHR", "0200", "0705", 0, "789", "2", "3"),
    ("SQ", "423", "BOM", "SIN", "2340", "0740", 1, "359", "2", "3"),
    ("AI", "119", "BOM", "JFK", "0055", "0705", 0, "77W", "2", "4"),
    ("6E", "5312", "BOM", "BLR", "0820", "1005", 0, "32N", "1", "1"),
    ("AI", "603", "BOM", "BLR", "1245", "1430", 0, "32N", "2", "2"),
    ("6E", "5313", "BLR", "BOM", "1100", "1245", 0, "32N", "1", "1"),
    ("AI", "639", "BOM", "MAA", "0910", "1110", 0, "320", "2", "1"),
    ("6E", "5321", "BOM", "MAA", "1800", "2000", 0, "32N", "1", "1"),
    # DXB <-> LHR / CDG / JFK / SIN / SYD / FRA
    ("EK", "1", "DXB", "LHR", "0745", "1225", 0, "388", "3", "3"),
    ("EK", "3", "DXB", "LHR", "1415", "1840", 0, "388", "3", "3"),
    ("BA", "106", "DXB", "LHR", "0150", "0615", 0, "789", "1", "5"),
    ("EK", "2", "LHR", "DXB", "1420", "0025", 1, "388", "3", "3"),
    ("EK", "4", "LHR", "DXB", "2040", "0645", 1, "388", "3", "3"),
    ("EK", "73", "DXB", "CDG", "0820", "1310", 0, "388", "3", "2C"),
    ("EK", "74", "CDG", "DXB", "1505", "0045", 1, "388", "2C", "3"),
    ("EK", "201", "DXB", "JFK", "0830", "1425", 0, "388", "3", "4"),
    ("EK", "202", "JFK", "DXB", "2300", "1940", 1, "388", "4", "3"),
    ("EK", "354", "DXB", "SIN", "0315", "1445", 0, "77W", "3", "1"),
    ("EK", "412", "DXB", "SYD", "1015", "0700", 1, "388", "3", "1"),
    ("EK", "45", "DXB", "FRA", "0830", "1315", 0, "77W", "3", "2"),
    # LHR <-> JFK / CDG / FRA / SIN / LAX / ORD
    ("BA", "117", "LHR", "JFK", "0825", "1120", 0, "77W", "5", "8"),
    ("BA", "177", "LHR", "JFK", "1310", "1605", 0, "77W", "5", "8"),
    ("VS", "3", "LHR", "JFK", "0905", "1210", 0, "351", "3", "4"),
    ("AA", "101", "LHR", "JFK", "0955", "1255", 0, "77W", "3", "8"),
    ("DL", "2", "LHR", "JFK", "1635", "1945", 0, "339", "3", "4"),
    ("BA", "112", "JFK", "LHR", "1830", "0630", 1, "77W", "8", "5"),
    ("VS", "4", "JFK", "LHR", "1820", "0620", 1, "351", "4", "3"),
    ("AA", "100", "JFK", "LHR", "1815", "0620", 1, "77W", "8", "3"),
    ("BA", "304", "LHR", "CDG", "0710", "0930", 0, "320", "5", "2B"),
    ("AF", "1681", "LHR", "CDG", "0915", "1135", 0, "223", "4", "2E"),
    ("BA", "303", "CDG", "LHR", "0730", "0750", 0, "320", "2B", "5"),
    ("LH", "901", "LHR", "FRA", "0830", "1110", 0, "32Q", "2", "1"),
    ("BA", "902", "LHR", "FRA", "0700", "0940", 0, "320", "5", "2"),
    ("SQ", "317", "LHR", "SIN", "1055", "0750", 1, "388", "2", "3"),
    ("SQ", "322", "SIN", "LHR", "2345", "0555", 1, "388", "3", "2"),
    ("BA", "269", "LHR", "LAX", "1525", "1840", 0, "351", "5", "B"),
    ("UA", "930", "LHR", "ORD", "1135", "1430", 0, "763", "2", "5"),
    # BLR / HYD / MAA / CCU / COK
    ("AI", "505", "BLR", "DEL", "1005", "1255", 0, "32N", "2", "3"),
    ("6E", "2185", "BLR", "DEL", "0700", "0950", 0, "32Q", "1", "2"),
    ("AI", "506", "DEL", "BLR", "0625", "0915", 0, "32N", "3", "2"),
    ("6E", "2186", "DEL", "BLR", "1630", "1920", 0, "32Q", "2", "1"),
    ("AI", "541", "HYD", "DEL", "0955", "1220", 0, "320", "1", "3"),
    ("6E", "517", "DEL", "HYD", "1340", "1600", 0, "32N", "2", "1"),
    ("AI", "439", "DEL", "MAA", "0700", "0955", 0, "321", "3", "1"),
    ("6E", "2051", "DEL", "CCU", "0815", "1035", 0, "32N", "1", "1"),
    ("AI", "764", "DEL", "CCU", "1800", "2015", 0, "32N", "3", "1"),
    ("EK", "565", "BLR", "DXB", "0430", "0700", 0, "77W", "2", "3"),
    ("SQ", "503", "BLR", "SIN", "2310", "0615", 1, "359", "2", "3"),
    ("EK", "531", "COK", "DXB", "0420", "0705", 0, "77W", "3", "3"),
    ("EK", "545", "MAA", "DXB", "0355", "0640", 0, "77W", "2", "3"),
    # US / Asia / Middle East hubs
    ("DL", "401", "JFK", "LAX", "0800", "1125", 0, "763", "4", "3"),
    ("AA", "1", "JFK", "LAX", "0700", "1020", 0, "321", "8", "4"),
    ("UA", "523", "EWR", "SFO", "0900", "1235", 0, "772", "C", "3"),
    ("SQ", "24", "SIN", "JFK", "1210", "1840", 0, "359", "3", "4"),
    ("NH", "802", "SIN", "NRT", "0610", "1420", 0, "789", "2", "1"),
    ("SQ", "231", "SIN", "SYD", "0045", "1135", 0, "388", "3", "1"),
    ("QR", "3", "DOH", "LHR", "0800", "1255", 0, "388", "", "4"),
    ("QR", "701", "DOH", "JFK", "0815", "1505", 0, "77W", "", "8"),
    ("TK", "717", "DEL", "IST", "0615", "1050", 0, "77W", "3", ""),
    ("TK", "1", "IST", "JFK", "1405", "1745", 0, "359", "", "1"),
    ("CX", "840", "HKG", "JFK", "1615", "1955", 0, "359", "1", "8"),
    ("QF", "1", "SYD", "SIN", "1550", "2120", 0, "388", "1", "1"),
]


def haversine_km(lat1: float, lon1: float, lat2: float, lon2: float) -> float:
    r = 6371.0
    p1, p2 = math.radians(lat1), math.radians(lat2)
    dp = math.radians(lat2 - lat1)
    dl = math.radians(lon2 - lon1)
    a = math.sin(dp / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(dl / 2) ** 2
    return 2 * r * math.asin(math.sqrt(min(1.0, a)))


def _hhmm_diff_minutes(dep: str, arr: str, day_off: int) -> int:
    dm = int(dep[:2]) * 60 + int(dep[2:])
    am = int(arr[:2]) * 60 + int(arr[2:]) + day_off * 1440
    diff = am - dm
    if diff <= 0:
        diff += 1440
    return diff


def seed_database(db: LocalDB, force: bool = False) -> None:
    """Populate offline reference tables, schedules, queues, and starter fares."""
    already = db.conn.execute("SELECT COUNT(*) AS c FROM airports").fetchone()["c"]
    if already > 0 and not force:
        return

    now = utc_now_iso()
    db.conn.executemany(
        "INSERT OR IGNORE INTO airports (iata, icao, name, city, country, country_code, lat, lon, elevation_ft, timezone, source, raw_json, updated_at) "
        "VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?)",
        [
            (
                a[0], a[1], a[2], a[3], a[4], a[5], a[6], a[7], a[8], a[9],
                "SIM",
                json.dumps({"iata": a[0], "icao": a[1], "name": a[2], "city": a[3], "country": a[4]}),
                now,
            )
            for a in AIRPORTS
        ],
    )
    db.conn.executemany(
        "INSERT OR IGNORE INTO airlines (iata, icao, name, callsign, country, prefix, alliance, source, raw_json, updated_at) "
        "VALUES (?,?,?,?,?,?,?,?,?,?)",
        [
            (
                al[0], al[1], al[2], al[3], al[4], al[5], al[6],
                "SIM",
                json.dumps({"iata": al[0], "icao": al[1], "name": al[2], "prefix": al[5]}),
                now,
            )
            for al in AIRLINES
        ],
    )
    db.conn.executemany(
        "INSERT OR IGNORE INTO countries (code, name, currency, region) VALUES (?,?,?,?)",
        COUNTRIES,
    )
    db.conn.executemany(
        "INSERT OR IGNORE INTO us_states (code, name) VALUES (?,?)",
        US_STATES,
    )
    db.conn.executemany(
        "INSERT OR IGNORE INTO aircraft (iata, icao, name, manufacturer, capacity, cabin_config, seat_layout, range_km) "
        "VALUES (?,?,?,?,?,?,?,?)",
        AIRCRAFT,
    )
    db.conn.executemany(
        "INSERT OR IGNORE INTO currency_rates (code, name, rate_to_usd, updated_at) VALUES (?,?,?,?)",
        [(c[0], c[1], c[2], now) for c in CURRENCY_RATES],
    )
    db.conn.executemany(
        "INSERT OR IGNORE INTO mct_rules (airport, arr_type, dep_type, arr_carrier, dep_carrier, minutes) "
        "VALUES (?,?,?,?,?,?)",
        MCT_RULES,
    )
    db.conn.executemany(
        "INSERT OR IGNORE INTO timatic_rules (country_code, country_name, passport_req, visa_req, health_req, currency_info, notes) "
        "VALUES (?,?,?,?,?,?,?)",
        TIMATIC_RULES,
    )
    db.conn.executemany(
        "INSERT OR IGNORE INTO queues (queue_num, category, name) VALUES (?,?,?)",
        DEFAULT_QUEUES,
    )

    airport_coords = {a[0]: (a[6], a[7]) for a in AIRPORTS}
    widebodies = {"332", "333", "339", "359", "351", "388", "763", "772", "77L", "77W", "788", "789", "781", "748"}

    for carrier, fnum, orig, dest, dep, arr, day_off, equip, ot, dt in CURATED_SCHEDULES:
        c1 = airport_coords.get(orig)
        c2 = airport_coords.get(dest)
        dist = int(haversine_km(c1[0], c1[1], c2[0], c2[1])) if (c1 and c2) else 1500
        dur = max(45, _hhmm_diff_minutes(dep, arr, day_off))
        # Rough flight duration adjustment using distance when timezone delta skews simple diff
        est_dur = int(dist / 13.0) + 35
        if abs(dur - est_dur) > 240:
            dur = est_dur
        if equip in widebodies:
            classes = {
                "F": 4, "A": 2, "J": 9, "C": 9, "D": 7, "I": 4,
                "W": 8, "E": 6, "Y": 9, "B": 9, "M": 9, "H": 8, "K": 7, "L": 6, "Q": 5, "V": 4, "N": 2,
            }
        else:
            classes = {
                "J": 6, "C": 6, "D": 4,
                "Y": 9, "B": 9, "M": 9, "H": 8, "K": 7, "L": 6, "Q": 4, "V": 3, "N": 2,
            }
        if carrier in {"6E", "QP", "FZ", "G9", "FR", "U2", "WN"}:
            classes = {"Y": 9, "B": 9, "M": 9, "H": 8, "K": 7, "L": 5, "Q": 4, "V": 3, "N": 2}
        meal = "M" if dist >= 900 else "S"
        airline_row = db.get_airline(carrier)
        callsign = f"{airline_row['icao']}{fnum}" if airline_row else f"{carrier}{fnum}"
        db.conn.execute(
            """
            INSERT OR IGNORE INTO schedules (
                airline, flight_num, callsign, origin, dest, dep_time, arr_time, day_offset,
                days_of_week, equipment, duration_min, distance_km, stops,
                origin_terminal, dest_terminal, meal, booking_classes_json,
                source, fr24_id, registration, updated_at
            ) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)
            """,
            (
                carrier, fnum, callsign, orig, dest, dep, arr, day_off,
                "1234567", equip, dur, dist, 0, ot, dt, meal, json.dumps(classes),
                "SIM", "", "", now,
            ),
        )

    # Seed sample starter fares for curated routes (in INR; engine converts for other currencies)
    seen_pairs: set[tuple[str, str, str]] = set()
    for carrier, _fnum, orig, dest, *_rest in CURATED_SCHEDULES:
        key = (orig, dest, carrier)
        if key in seen_pairs:
            continue
        seen_pairs.add(key)
        c1 = airport_coords.get(orig)
        c2 = airport_coords.get(dest)
        dist = haversine_km(c1[0], c1[1], c2[0], c2[1]) if (c1 and c2) else 1500.0
        base_y = round(max(3200.0, dist * 6.8 + 1800.0), -2)
        tiers = [
            (f"N{carrier[:1]}SPL", "N", "Y", "OW", 0.58, "3D", "3M", 0, 4500.0, "1PC"),
            (f"V{carrier[:1]}SAVER", "V", "Y", "OW", 0.68, "-", "6M", 0, 3500.0, "1PC"),
            (f"Q{carrier[:1]}VAL", "Q", "Y", "OW", 0.78, "-", "6M", 0, 2800.0, "1PC"),
            (f"L{carrier[:1]}STD", "L", "Y", "OW", 0.88, "-", "12M", 1, 2000.0, "2PC"),
            (f"K{carrier[:1]}FLEX", "K", "Y", "OW", 0.96, "-", "12M", 1, 1500.0, "2PC"),
            (f"M{carrier[:1]}STD", "M", "Y", "OW", 1.10, "-", "12M", 1, 1000.0, "2PC"),
            (f"Y{carrier[:1]}FULL", "Y", "Y", "OW", 1.45, "-", "12M", 1, 0.0, "2PC"),
            (f"D{carrier[:1]}BUS", "D", "C", "OW", 2.90, "-", "12M", 1, 2500.0, "2PC"),
            (f"J{carrier[:1]}FULL", "J", "C", "OW", 3.65, "-", "12M", 1, 0.0, "3PC"),
        ]
        if carrier not in {"6E", "QP", "FZ", "G9", "FR", "U2", "WN"} and dist > 2500:
            tiers.append((f"F{carrier[:1]}FIRST", "F", "F", "OW", 5.80, "-", "12M", 1, 0.0, "3PC"))
        for basis, rbd, cabin, ow_rt, mult, min_s, max_s, refl, chg, bag in tiers:
            amt = round(base_y * mult, -1)
            rule = (
                f"FARE BASIS {basis} ({carrier}) {orig}-{dest}\n"
                f"PENALTIES: {'REFUNDABLE' if refl else 'NON-REFUNDABLE'}. "
                f"CHANGE FEE: INR {int(chg)}.\n"
                f"BAGGAGE: {bag}. MIN STAY: {min_s}. MAX STAY: {max_s}.\n"
                f"ADVANCE PURCHASE: {'7 DAYS' if rbd in ('N','V') else 'NONE'}."
            )
            db.conn.execute(
                """
                INSERT OR IGNORE INTO fares (
                    origin, dest, carrier, fare_basis, rbd, cabin, ow_rt, base_amount, currency,
                    min_stay, max_stay, refundable, change_fee, baggage, rules_text, valid_from, valid_to
                ) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)
                """,
                (
                    orig, dest, carrier, basis, rbd, cabin, ow_rt, amt, "INR",
                    min_s, max_s, refl, chg, bag, rule, "2026-01-01", "2027-12-31",
                ),
            )
    db.conn.commit()


def ensure_dynamic_route(db: LocalDB, origin: str, dest: str) -> list[dict[str, Any]]:
    """Synthesize plausible schedules + fares for any valid airport pair not in curated list."""
    orig_ap = db.get_airport(origin)
    dest_ap = db.get_airport(dest)
    if not orig_ap or not dest_ap or orig_ap["iata"] == dest_ap["iata"]:
        return []

    dist = haversine_km(
        orig_ap["lat"] or 0.0,
        orig_ap["lon"] or 0.0,
        dest_ap["lat"] or 0.0,
        dest_ap["lon"] or 0.0,
    )
    dur = max(55, int(dist / 13.0) + 35)
    same_country = orig_ap["country_code"] == dest_ap["country_code"]

    if same_country and orig_ap["country_code"] == "IN":
        carriers = ["AI", "6E", "QP"]
    elif orig_ap["country_code"] == "IN" or dest_ap["country_code"] == "IN":
        carriers = ["AI", "EK", "QR", "6E"]
    elif same_country and orig_ap["country_code"] == "US":
        carriers = ["AA", "DL", "UA"]
    elif orig_ap["country_code"] == "GB" or dest_ap["country_code"] == "GB":
        carriers = ["BA", "VS", "LH"]
    else:
        carriers = ["EK", "LH", "SQ", "TK"]

    equip = "359" if dist > 5500 else ("788" if dist > 3000 else "32N")
    times = [("0715", 0), ("1325", 0), ("2110", 0)]
    now = utc_now_iso()
    created: list[dict[str, Any]] = []

    for idx, carrier in enumerate(carriers[:3]):
        dep, _ = times[idx % len(times)]
        dep_total = int(dep[:2]) * 60 + int(dep[2:]) + dur
        day_off = dep_total // 1440
        rem = dep_total % 1440
        arr = f"{rem // 60:02d}{rem % 60:02d}"
        seed_num = (sum(ord(ch) for ch in (orig_ap["iata"] + dest_ap["iata"] + carrier)) % 800) + 100
        fnum = str(seed_num + idx * 7)
        classes = {
            "J": 7, "C": 7, "D": 5, "Y": 9, "B": 9, "M": 9, "H": 8, "K": 6, "L": 5, "Q": 4, "V": 3, "N": 2
        }
        al = db.get_airline(carrier)
        callsign = f"{al['icao']}{fnum}" if al else f"{carrier}{fnum}"
        db.conn.execute(
            """
            INSERT OR IGNORE INTO schedules (
                airline, flight_num, callsign, origin, dest, dep_time, arr_time, day_offset,
                days_of_week, equipment, duration_min, distance_km, stops,
                origin_terminal, dest_terminal, meal, booking_classes_json,
                source, fr24_id, registration, updated_at
            ) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)
            """,
            (
                carrier, fnum, callsign, orig_ap["iata"], dest_ap["iata"],
                dep, arr, day_off, "1234567", equip, dur, int(dist), 0,
                "1", "1", "M" if dist >= 900 else "S", json.dumps(classes),
                "SIM", "", "", now,
            ),
        )
        # Seed matching fares too
        base_y = round(max(3200.0, dist * 6.8 + 1800.0), -2)
        for basis, rbd, cabin, mult, refl, chg, bag in [
            (f"V{carrier[:1]}SAVER", "V", "Y", 0.68, 0, 3500.0, "1PC"),
            (f"Q{carrier[:1]}VAL", "Q", "Y", 0.78, 0, 2800.0, "1PC"),
            (f"L{carrier[:1]}STD", "L", "Y", 0.88, 1, 2000.0, "2PC"),
            (f"M{carrier[:1]}STD", "M", "Y", 1.10, 1, 1000.0, "2PC"),
            (f"Y{carrier[:1]}FULL", "Y", "Y", 1.45, 1, 0.0, "2PC"),
            (f"J{carrier[:1]}FULL", "J", "C", 3.65, 1, 0.0, "3PC"),
        ]:
            db.conn.execute(
                """
                INSERT OR IGNORE INTO fares (
                    origin, dest, carrier, fare_basis, rbd, cabin, ow_rt, base_amount, currency,
                    min_stay, max_stay, refundable, change_fee, baggage, rules_text, valid_from, valid_to
                ) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)
                """,
                (
                    orig_ap["iata"], dest_ap["iata"], carrier, basis, rbd, cabin, "OW",
                    round(base_y * mult, -1), "INR", "-", "12M", refl, chg, bag,
                    f"FARE BASIS {basis} ({carrier}) {orig_ap['iata']}-{dest_ap['iata']}",
                    "2026-01-01", "2027-12-31",
                ),
            )
        created.append({"airline": carrier, "flight_num": fnum, "origin": orig_ap["iata"], "dest": dest_ap["iata"]})
    db.conn.commit()
    return created
