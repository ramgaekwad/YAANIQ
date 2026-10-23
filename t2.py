import pandas as pd
import numpy as np
import matplotlib.pyplot as plt
import seaborn as sns
from sklearn.model_selection import train_test_split

# ==========================================
# 1. Load the Data
# ==========================================
print("Loading dataset...")
df = pd.read_csv("ev_battery_telemetry.csv")

# Basic sanity check
print(f"Dataset shape: {df.shape}")
print(df.info())

# ==========================================
# 2. Exploratory Data Analysis (EDA)
# ==========================================
# Set visualization style
sns.set_theme(style="whitegrid")

# A. Distribution of the Target Variable (State of Health)
plt.figure(figsize=(8, 5))
sns.histplot(df["SoH_Target"], bins=30, kde=True, color="blue")
plt.title("Distribution of Battery State of Health (SoH %)")
plt.xlabel("SoH %")
plt.ylabel("Frequency")
plt.axvline(80, color='red', linestyle='--', label="End of Life (80%)")
plt.legend()
plt.tight_layout()
plt.savefig("eda_soh_distribution.png")
print("Saved 'eda_soh_distribution.png'")
plt.close()

# B. Correlation Heatmap
# We drop non-numeric columns for the correlation matrix
plt.figure(figsize=(10, 8))
corr_matrix = df.drop(columns=["Vehicle_ID", "Battery_Chemistry"]).corr()
sns.heatmap(corr_matrix, annot=True, cmap="coolwarm", fmt=".2f", vmin=-1, vmax=1)
plt.title("Feature Correlation with Battery Degradation")
plt.tight_layout()
plt.savefig("eda_correlation_heatmap.png")
print("Saved 'eda_correlation_heatmap.png'")
plt.close()

# C. Bivariate Analysis: Cycles vs. SoH based on Chemistry
plt.figure(figsize=(9, 6))
sns.scatterplot(
    data=df, x="Cycle_Count", y="SoH_Target", hue="Battery_Chemistry", alpha=0.6
)
plt.title("Degradation over Cycles by Battery Chemistry")
plt.xlabel("Cycle Count")
plt.ylabel("State of Health (%)")
plt.tight_layout()
plt.savefig("eda_cycles_vs_soh.png")
print("Saved 'eda_cycles_vs_soh.png'")
plt.close()

# ==========================================
# 3. Data Leakage-Free Train/Test Split
# ==========================================
# We separate the target variable from the features
X = df.drop(columns=["SoH_Target"])
y = df["SoH_Target"]

# We use an 80/20 split. 
# random_state ensures reproducibility (you get the same split every time you run it)
X_train, X_test, y_train, y_test = train_test_split(
    X, y, test_size=0.20, random_state=42
)

print("\n--- Split Complete ---")
print(f"Training features shape: {X_train.shape}")
print(f"Testing features shape: {X_test.shape}")
print(f"Training target shape: {y_train.shape}")
print(f"Testing target shape: {y_test.shape}")
