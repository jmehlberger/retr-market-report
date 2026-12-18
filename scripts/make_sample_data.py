#!/usr/bin/env python3
"""Write tests/fixtures/sample_retr.csv: a synthetic RETR export (invented names and addresses) for tests and the demo report."""
import csv, random
from pathlib import Path

HEADER = ['County', 'Document Number', 'Recorded Date', 'Document Type', 'Document Explain', 'Conveyance Type', 'Conveyance Explain', 'Conveyance Date', 'Original Land Contract Date', 'Grantor/Grantee Relationship', 'Grantor/Grantee Explain', 'Ownership Type', 'Ownership Explain', 'Rights Retained by Grantor', 'Rights Retained Explain', 'Municipality', 'Part of Parcel Transferred', 'Parcel Number', 'Property Type', 'Property Use Type', 'Property Use Sub Type', 'Number of Units', 'Property Explain', 'Primary Residence of Grantee?', 'Physical Address', 'Section', 'Township', 'Range', 'Meridian', 'Subdivision Name', 'Lot Number', 'Block Number', 'Condominium Name', 'Unit Number', 'Square Feet', 'Acres', 'MFL/PFC Acres', 'Feet of Water Frontage', 'Grantor Type', 'Grantor Explain', 'Grantor Name', 'Grantor Country', 'Grantor Address', 'Grantor Has Agent?', 'Grantor Agent Name', 'Grantor Agent Country', 'Grantor Agent Address', 'Grantee Type', 'Grantee Explain', 'Grantee Name', 'Grantee Country', 'Grantee Address', 'Grantee Has Agent?', 'Grantee Agent Name', 'Grantee Agent Country', 'Grantee Agent Address', 'Fee Exemption', 'Estimated Value', 'Sale Price', 'Transfer Fee Due', 'Previous Document Number', 'State Where Filed', 'Date Filed', 'Acquired by Corporation Date', 'Domestic Partnership Date', 'Personal Property Excluded', 'Personal Property Included', 'Preparer Name', 'Tax Bill Name', 'Tax Bill Country', 'Tax Bill Address', 'Has Financing?', 'Financing - Conventional', 'Financing - Government', 'Financing - Assumed Existing', 'Financing - From Seller', 'Financing - Third Party', 'Legal Description']

TOWNS = ["Madison, City of"] * 5 + ["Fitchburg, City of", "Sun Prairie, City of", "Middleton, City of", "Verona, City of", "Stoughton, City of"]
STREETS = ["Oak Hollow Dr", "Lakeview Ave", "Prairie Rose Ln", "Birchwood Ct", "Mill Pond Rd", "Harbor St", "Cedar Ridge Way",
           "Quarry Hill Rd", "Linden St", "Spruce Ter", "Fox Run", "Meadowlark Dr", "Old Mill Rd", "Kettle Moraine Ct"]
WORDS = ["Maple", "Granite", "Juniper", "Summit", "Willow", "Ridgeline", "Lakeshore", "Northstar", "Bluestem", "Ironwood",
         "Harvest", "Copper", "Silverleaf", "Driftwood", "Badger", "Orchard"]


def rec(doc, date, town, addr, units, price, seller, buyer, **kw):
    r = dict.fromkeys(HEADER, "")
    r.update({"County": "Dane", "Document Number": str(doc), "Recorded Date": date, "Document Type": "Warranty deed",
              "Conveyance Type": "Sale", "Conveyance Date": date, "Grantor/Grantee Relationship": "No relationship",
              "Ownership Type": "Full", "Rights Retained by Grantor": "None", "Municipality": town,
              "Part of Parcel Transferred": "1. Entire parcel", "Parcel Number": f"251/0709{doc}",
              "Property Type": "Land and buildings/improvements", "Property Use Type": "Multi-family",
              "Number of Units": str(units), "Physical Address": addr, "Acres": "0.50",
              "Grantor Type": "Limited liability company", "Grantor Name": seller[0], "Grantor Country": "USA",
              "Grantor Address": seller[1], "Grantor Has Agent?": "Yes", "Grantor Agent Name": seller[2],
              "Grantee Type": "Limited liability company", "Grantee Name": buyer[0], "Grantee Country": "USA",
              "Grantee Address": buyer[1], "Grantee Has Agent?": "Yes", "Grantee Agent Name": buyer[2],
              "Sale Price": f"${price:,.2f}", "Estimated Value": "$0.00", "Legal Description": f"Lot 1, {town}, Dane County, Wisconsin."})
    r.update(kw)
    return r


def party(rng, i):
    w = rng.choice(WORDS)
    return (f"{w.upper()} {rng.choice(['HOLDINGS', 'PROPERTIES', 'APARTMENTS', 'CAPITAL'])} {i}, LLC",
            f"{rng.randint(100, 9999)} {rng.choice(STREETS).upper()} MADISON WI 537{rng.randint(10, 19)}",
            f"{rng.choice(['ALEX', 'JORDAN', 'SAM', 'RILEY', 'CASEY', 'MORGAN'])} {surname(i)}")


def surname(i):
    """Unique invented surname per index, so unrelated test parties never share one by accident."""
    syl = ["BRA", "KEL", "MOR", "TAN", "VIS", "LON", "DER", "SUN", "HAL", "RIK"]
    return (syl[i % 10] + syl[i // 10 % 10].lower() + syl[i // 100 % 10].lower()).title().upper()


def main():
    rng = random.Random(7)
    rows, doc = [], 7000100
    for i in range(22):
        q4 = i % 2
        m = rng.choice([10, 11, 12]) if q4 else rng.choice([7, 8, 9])
        units = rng.choice([5, 6, 8, 8, 10, 12, 16, 24, 32, 48, 60])
        ppu = rng.gauss(185000 if q4 else 170000, 28000)
        rows.append(rec(doc + i, f"{m:02d}-{rng.randint(1, 28):02d}-2026", rng.choice(TOWNS),
                        f"{rng.randint(100, 9999)} {rng.choice(STREETS).upper()}", units, round(units * ppu, -3),
                        party(rng, i), party(rng, i + 100)))
    # one seller, one buyer, two buildings, same day
    s, b = party(rng, 201), party(rng, 202)
    rows += [rec(7000200, "11-14-2026", "Madison, City of", "4100 LAKEVIEW AVE", 72, 16_200_000, s, b),
             rec(7000201, "11-14-2026", "Madison, City of", "4200 LAKEVIEW AVE", 54, 12_400_000, s, b)]
    # removed by rules
    rows += [
        rec(7000210, "08-03-2026", "Madison, City of", "12 HARBOR ST", 40, 260_000, party(rng, 210), party(rng, 211),
            **{"Property Type": "Condominium", "Condominium Name": "HARBOR POINT CONDOMINIUM", "Unit Number": "12"}),
        rec(7000211, "10-09-2026", "Verona, City of", "88 FOX RUN", 8, 0, ("SMITH, PAT", "1 ELM ST MADISON WI 53711", ""),
            ("FOX RUN 88, LLC", "1 ELM ST MADISON WI 53711", "PAT SMITH"), **{"Grantor Type": "Individual",
            "Conveyance Type": "Member(s) to LLC or LLC to member(s)", "Grantor/Grantee Relationship": "Shareholder/partner/member",
            "Grantor/Grantee Explain": "Sole member into LLC", "Fee Exemption": "15s - LLC/sole or family"}),
        rec(7000212, "12-02-2026", "Stoughton, City of", "5 LINDEN ST", 6, 0, party(rng, 212), party(rng, 213),
            **{"Conveyance Type": "Affidavit of correction/correction instrument", "Fee Exemption": "3 - Correct prior",
               "Previous Document Number": "7000150"}),
        rec(7000213, "09-19-2026", "Middleton, City of", "300 QUARRY HILL RD", 20, 410_000,
            ("QUARRY HILL I, LLC", "77 STATE ST MADISON WI 53703", "DANA REYES"),
            ("QUARRY HILL II, LLC", "77 STATE ST MADISON WI 53703", "DANA REYES")),
    ]
    # flagged, kept with a footnote
    rows += [
        rec(7000220, "10-21-2026", "Fitchburg, City of", "17 MEADOWLARK DR", 6, 1_020_000,
            ("NORDQUIST FAMILY TRUST", "9 BAY RD MADISON WI 53704", "ERIK NORDQUIST"),
            ("MEADOWLARK 17, LLC", "40 PARK ST VERONA WI 53593", "LENA NORDQUIST")),
        rec(7000221, "12-04-2026", "Sun Prairie, City of", "610 CEDAR RIDGE WAY", 24, 1_600_000, party(rng, 221), party(rng, 222),
            **{"Legal Description": "Lots 1 and 2, Sun Prairie, Dane County, Wisconsin. Property Address: 610 Cedar Ridge Way, "
                                    "Sun Prairie, WI. Property Address: 620 Cedar Ridge Way, Sun Prairie, WI."}),
        rec(7000222, "11-03-2026", "Stoughton, City of", "44 SPRUCE TER", 24, 230_000, party(rng, 223), party(rng, 224)),
    ]
    out = Path(__file__).resolve().parents[1] / "tests" / "fixtures" / "sample_retr.csv"
    with open(out, "w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, HEADER)
        w.writeheader()
        w.writerows(rows)
    print(f"wrote {len(rows)} records to {out}")


if __name__ == "__main__":
    main()
