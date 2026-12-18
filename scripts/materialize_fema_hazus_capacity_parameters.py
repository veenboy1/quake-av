"""Materialize FEMA Hazus 6.1 Chapter 5 capacity parameters for SF types."""
import csv
import hashlib
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
DEST = ROOT / "data/model_parameters/fema-hazus-6.1-capacity-curves.csv"
SHA = ROOT / "data/model_parameters/fema-hazus-6.1-capacity-curves.sha256"
SOURCE = "FEMA Hazus Earthquake Model Technical Manual 6.1, Tables 5-8 through 5-15 and 5-42; https://www.fema.gov/sites/default/files/documents/fema_hazus-earthquake-model-technical-manual-6-1.pdf"

LEVELS = ("HC", "MC", "LC", "PC")

# FEMA Table 5-8: (roof height ft, Te s, alpha1, alpha2, gamma, lambda).
PROPERTIES = {
    "W1": (14, .35, .75, .75, 1.5, 3.0),
    "W2": (24, .40, .75, .75, 1.5, 2.5),
    "S1L": (24, .50, .80, .75, 1.5, 3.0),
    "S1M": (60, 1.08, .80, .75, 1.25, 3.0),
    "S1H": (156, 2.21, .75, .60, 1.10, 3.0),
    "C1L": (20, .40, .80, .75, 1.5, 3.0),
    "C1M": (50, .75, .80, .75, 1.25, 3.0),
    "C1H": (120, 1.45, .75, .60, 1.10, 3.0),
    "C2L": (20, .35, .75, .75, 1.5, 2.5),
    "C2M": (50, .56, .75, .75, 1.25, 2.5),
    "C2H": (120, 1.09, .65, .60, 1.10, 2.5),
    "RM1L": (20, .35, .75, .75, 1.5, 2.0),
    "RM1M": (50, .56, .75, .75, 1.25, 2.0),
    "RM2L": (20, .35, .75, .75, 1.5, 2.0),
    "RM2M": (50, .56, .75, .75, 1.25, 2.0),
    "RM2H": (120, 1.09, .65, .60, 1.10, 2.0),
    "URML": (15, .35, .50, .75, 1.5, 2.0),
    "URMM": (35, .50, .75, .75, 1.25, 2.0),
}

# FEMA Tables 5-10 to 5-15: (Dy in, Ay g, Du in, Au g).
# Keys are the four requested vintage levels: high, moderate, low, pre-code.
CAPACITY = {
    "HC": {
        "W1": (.48,.400,11.51,1.200), "W2": (.626,.400,12.528,1.000),
        "S1L": (.611,.250,14.667,.749), "S1M": (1.775,.156,28.400,.468), "S1H": (4.657,.098,55.884,.293),
        "C1L": (.391,.250,9.387,.749), "C1M": (1.152,.208,18.436,.624), "C1H": (2.011,.098,24.130,.293),
        "C2L": (.480,.400,9.592,1.000), "C2M": (1.038,.333,13.841,.833), "C2H": (2.939,.254,29.394,.635),
        "RM1L": (.639,.533,10.229,1.066), "RM1M": (1.384,.444,14.760,.889),
        "RM2L": (.639,.533,10.229,1.066), "RM2M": (1.384,.444,14.760,.889), "RM2H": (3.918,.338,31.346,.677),
        "URML": (.240,.200,2.397,.400), "URMM": (.272,.111,1.812,.222),
    },
    "MC": {
        "W1": (.36,.300,6.475,.900), "W2": (.313,.200,4.698,.500),
        "S1L": (.306,.125,5.500,.375), "S1M": (.888,.078,10.651,.234), "S1H": (2.329,.049,20.957,.147),
        "C1L": (.196,.125,3.520,.375), "C1M": (.576,.104,6.914,.312), "C1H": (1.005,.049,9.049,.147),
        "C2L": (.240,.200,3.597,.500), "C2M": (.519,.167,5.191,.417), "C2H": (1.470,.127,11.023,.317),
        "RM1L": (.320,.267,3.836,.533), "RM1M": (.692,.222,5.535,.444),
        "RM2L": (.320,.267,3.836,.533), "RM2M": (.692,.222,5.535,.444), "RM2H": (1.959,.169,11.755,.338),
        "URML": (.240,.200,2.397,.400), "URMM": (.272,.111,1.812,.222),
    },
    "LC": {
        "W1": (.24,.200,4.316,.600), "W2": (.157,.100,2.349,.250),
        "S1L": (.153,.062,2.292,.187), "S1M": (.444,.039,4.437,.117), "S1H": (1.164,.024,8.732,.073),
        "C1L": (.098,.062,1.467,.187), "C1M": (.288,.052,2.881,.156), "C1H": (.503,.024,3.770,.073),
        "C2L": (.120,.100,1.499,.250), "C2M": (.260,.083,2.163,.208), "C2H": (.735,.063,4.593,.159),
        "RM1L": (.160,.133,1.598,.267), "RM1M": (.346,.111,2.306,.222),
        "RM2L": (.160,.133,1.598,.267), "RM2M": (.346,.111,2.306,.222), "RM2H": (.980,.085,4.898,.169),
        "URML": (.240,.200,2.397,.400), "URMM": (.272,.111,1.812,.222),
    },
    "PC": {
        "W1": (.24,.200,4.316,.600), "W2": (.157,.100,2.349,.250),
        "S1L": (.153,.062,2.292,.187), "S1M": (.444,.039,4.437,.117), "S1H": (1.164,.024,8.732,.073),
        "C1L": (.098,.062,1.467,.187), "C1M": (.288,.052,2.881,.156), "C1H": (.503,.024,3.770,.073),
        "C2L": (.120,.100,1.499,.250), "C2M": (.260,.083,2.163,.208), "C2H": (.735,.063,4.593,.159),
        "RM1L": (.160,.133,1.598,.267), "RM1M": (.346,.111,2.306,.222),
        "RM2L": (.160,.133,1.598,.267), "RM2M": (.346,.111,2.306,.222), "RM2H": (.980,.085,4.898,.169),
        "URML": (.240,.200,2.397,.400), "URMM": (.272,.111,1.812,.222),
    },
}

# FEMA Table 5-9 ductility μ, in HC/MC/LC/PC order.
DUCTILITY = {
    "W1": (8,6,6,6), "W2": (8,6,6,6),
    "S1L": (8,6,5,5), "S1M": (5.3,4,3.3,3.3), "S1H": (4,3,2.5,2.5),
    "C1L": (8,6,5,5), "C1M": (5.3,4,3.3,3.3), "C1H": (4,3,2.5,2.5),
    "C2L": (8,6,5,5), "C2M": (5.3,4,3.3,3.3), "C2H": (4,3,2.5,2.5),
    "RM1L": (8,6,5,5), "RM1M": (5.3,4,3.3,3.3),
    "RM2L": (8,6,5,5), "RM2M": (5.3,4,3.3,3.3), "RM2H": (4,3,2.5,2.5),
    "URML": (None,None,5,5), "URMM": (None,None,3.3,3.3),
}

# FEMA Table 5-42 long-duration degradation k, in HC/MC/LC/PC order.
KAPPA_LONG = {
    "W1": (.50,.30,.20,.10), "W2": (.40,.20,.10,0.0),
    "S1L": (.40,.20,.10,0.0), "S1M": (.40,.20,.10,.20), "S1H": (.40,.20,.10,.20),
    "C1L": (.40,.20,.10,0.0), "C1M": (.40,.20,.10,0.0), "C1H": (.40,.20,.10,0.0),
    "C2L": (.40,.20,.10,0.0), "C2M": (.40,.20,.10,0.0), "C2H": (.40,.20,.10,0.0),
    "RM1L": (.40,.20,.10,0.0), "RM1M": (.40,.20,.10,0.0),
    "RM2L": (.40,.20,.10,0.0), "RM2M": (.40,.20,.10,0.0), "RM2H": (.40,.20,.10,0.0),
    "URML": (.10,.10,.10,0.0), "URMM": (.10,.10,.10,0.0),
}


def main() -> None:
    DEST.parent.mkdir(parents=True, exist_ok=True)
    fields = ["building_type", "design_level", "yield_displacement_in", "yield_acceleration_g",
              "ultimate_displacement_in", "ultimate_acceleration_g", "roof_height_ft", "period_s",
              "alpha1", "alpha2", "gamma", "lambda", "ductility_mu", "kappa_long_duration",
              "capacity_beta", "elastic_damping_pct", "source"]
    rows = []
    for typ, prop in PROPERTIES.items():
        for i, level in enumerate(LEVELS):
            dy, ay, du, au = CAPACITY[level][typ]
            h, te, a1, a2, gamma, lam = prop
            mu = DUCTILITY[typ][i]
            kappa = KAPPA_LONG[typ][i]
            rows.append({"building_type": typ, "design_level": level,
                         "yield_displacement_in": dy, "yield_acceleration_g": ay,
                         "ultimate_displacement_in": du, "ultimate_acceleration_g": au,
                         "roof_height_ft": h, "period_s": te, "alpha1": a1, "alpha2": a2,
                         "gamma": gamma, "lambda": lam, "ductility_mu": mu,
                         "kappa_long_duration": kappa,
                         "capacity_beta": .30 if level == "PC" else .25,
                         "elastic_damping_pct": 5.0, "source": SOURCE})
    with DEST.open("w", newline="", encoding="utf-8") as stream:
        writer = csv.DictWriter(stream, fieldnames=fields)
        writer.writeheader()
        writer.writerows(rows)
    digest = hashlib.sha256(DEST.read_bytes()).hexdigest()
    SHA.write_text(f"{digest}  {DEST.name}\n", encoding="ascii")
    print(f"Wrote {DEST.relative_to(ROOT)} ({len(rows)} rows; SHA-256 {digest})")


if __name__ == "__main__":
    main()
