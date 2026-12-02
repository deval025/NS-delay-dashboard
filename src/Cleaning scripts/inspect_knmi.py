import numpy as np
from netCDF4 import Dataset
from pathlib import Path

PROJECT_DIR = Path(__file__).resolve().parents[2]

file_path = (
    PROJECT_DIR
    / "data"
    / "KNMI_data"
    / "2025"
    / "06260.nc"
)

with Dataset(file_path, "r") as dataset:

    print("\nGLOBAL ATTRIBUTES")
    for attribute in dataset.ncattrs():
        print(f"{attribute}: {dataset.getncattr(attribute)}")

    print("\nDIMENSIONS")
    for name, dimension in dataset.dimensions.items():
        print(f"{name}: {len(dimension)}")

    print("\nVARIABLES")
    for name, variable in dataset.variables.items():
        print(f"\n{name}")
        print(f"  Dimensions: {variable.dimensions}")
        print(f"  Shape: {variable.shape}")
        print(f"  Data type: {variable.dtype}")

        if hasattr(variable, "units"):
            print(f"  Units: {variable.units}")

        if hasattr(variable, "long_name"):
            print(f"  Description: {variable.long_name}")

    print("\nMISSING VALUE CHECK")

    variables = ["T", "RH", "FH", "FX", "W1", "W2", "W3", "W5", "W6"]

    for name in variables:
        data = dataset.variables[name][:]

        print(
            f"{name}: "
            f"missing={np.ma.count_masked(data)}, "
            f"total={data.size}"
        )

