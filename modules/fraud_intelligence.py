
import json
from datetime import UTC, datetime
from pathlib import Path

import matplotlib.pyplot as plt
import numpy as np
import pandas as pd

from modules.report_paths import get_report_dir

# ============================================================
# PATH CONFIGURATION
# ============================================================

BASE_DIR = Path(__file__).resolve().parent.parent

from backend.services.master_excel import MASTER as INPUT_PATH

DATA_DIR = BASE_DIR / "data" / "fraud_intelligence"
REPORT_DIR = get_report_dir("fraud_intelligence")

DATA_DIR.mkdir(parents=True, exist_ok=True)
REPORT_DIR = Path(REPORT_DIR)
REPORT_DIR.mkdir(parents=True, exist_ok=True)


# ============================================================
# DARK THEME
# ============================================================

COLORS = {
    "background": "#0B1120",
    "card": "#151F32",
    "text": "#F1F5F9",
    "muted": "#94A3B8",
    "green": "#22C55E",
    "red": "#EF4444",
    "cyan": "#06B6D4",
    "purple": "#A78BFA",
    "orange": "#F59E0B",
    "blue": "#3B82F6"
}

plt.rcParams.update({
    "figure.facecolor": COLORS["background"],
    "axes.facecolor": COLORS["card"],
    "axes.edgecolor": COLORS["muted"],
    "axes.labelcolor": COLORS["text"],
    "text.color": COLORS["text"],
    "xtick.color": COLORS["muted"],
    "ytick.color": COLORS["muted"],
    "font.size": 11,
    "figure.dpi": 120,
    "savefig.facecolor": COLORS["background"]
})


# ============================================================
# LOAD DATA
# ============================================================

def load_data():

    print("\nLoading FraudShield intelligence dataset...")

    df = pd.read_csv(INPUT_PATH)

    required_columns = [
        "transaction_id",
        "customer_id",
        "timestamp",
        "Class",
        "fraud_type",
        "transaction_type",
        "merchant_id",
        "payee_id",
        "device_change",
        "unusual_transaction_time",
        "new_merchant_for_customer",
        "new_payee",
        "amount_deviation_ratio",
        "distance_from_home_km"
    ]

    missing = [
        col for col in required_columns
        if col not in df.columns
    ]

    if missing:
        raise ValueError(
            f"Required columns missing: {missing}"
        )

    df["timestamp"] = pd.to_datetime(
        df["timestamp"], errors="raise"
    )

    if df[required_columns].isna().any().any():
        # Merchant/payee IDs and spending ratios may be
        # legitimately missing. Check essential fields only.
        essential = [
            "transaction_id",
            "customer_id",
            "timestamp",
            "Class",
            "fraud_type",
            "transaction_type",
            "device_change",
            "unusual_transaction_time",
            "new_merchant_for_customer",
            "new_payee",
            "distance_from_home_km"
        ]

        if df[essential].isna().any().any():
            raise ValueError(
                "Essential intelligence fields contain missing values"
            )

    if not df["Class"].isin([0, 1]).all():
        raise ValueError(
            "Class must contain only 0 and 1"
        )

    if df["transaction_id"].duplicated().any():
        raise ValueError(
            "Duplicate transaction IDs detected"
        )

    df = df.sort_values(
        ["timestamp", "transaction_id"],
        kind="stable"
    ).reset_index(drop=True)

    print("Dataset loaded successfully!")
    print("Total transactions:", len(df))

    return df


# ============================================================
# CHART HELPERS
# ============================================================

def format_chart(ax, title, xlabel, ylabel):

    ax.set_title(
        title,
        fontsize=15,
        fontweight="bold",
        pad=18
    )

    ax.set_xlabel(xlabel, labelpad=10)
    ax.set_ylabel(ylabel, labelpad=10)

    ax.grid(
        axis="y",
        alpha=0.15,
        linestyle="--"
    )

    ax.set_axisbelow(True)

    for spine in ["top", "right"]:
        ax.spines[spine].set_visible(False)


def save_chart(filename):

    plt.tight_layout()

    plt.savefig(
        REPORT_DIR / filename,
        dpi=180,
        bbox_inches="tight"
    )

    plt.close()


def plot_fraud_rates(summary, category, title, filename):

    if summary.empty:
        print("No applicable records for:", title)
        return

    fig, ax = plt.subplots(figsize=(10, 5.5))

    labels = summary[category].astype(str).tolist()

    rates = summary["fraud_rate"].fillna(0).to_numpy()

    palette = [
        COLORS["cyan"],
        COLORS["purple"],
        COLORS["orange"],
        COLORS["red"],
        COLORS["green"],
        COLORS["blue"]
    ]

    colors = [
        palette[i % len(palette)]
        for i in range(len(labels))
    ]

    bars = ax.bar(
        labels,
        rates,
        color=colors,
        width=0.65
    )

    for bar, rate, count in zip(
        bars,
        rates,
        summary["transactions"]
    ):
        ax.text(
            bar.get_x() + bar.get_width() / 2,
            bar.get_height() + 0.4,
            f"{rate:.2f}%\n(n={count:,})",
            ha="center",
            va="bottom",
            fontsize=9,
            color=COLORS["text"]
        )

    ax.set_ylim(
        0,
        max(float(np.max(rates)) * 1.25, 2)
    )

    format_chart(
        ax,
        title,
        category.replace("_", " ").title(),
        "Fraud Rate (%)"
    )

    ax.tick_params(axis="x", rotation=15)

    save_chart(filename)


# ============================================================
# SUMMARY CALCULATION
# ============================================================

def calculate_fraud_summary(df, column):

    summary = (
        df.groupby(column, observed=True, dropna=False)["Class"]
        .agg(
            transactions="count",
            fraud_cases="sum",
            fraud_rate="mean"
        )
        .reset_index()
    )

    summary["fraud_rate"] *= 100

    return summary


# ============================================================
# OVERALL DATASET OVERVIEW
# ============================================================

def dataset_overview(df):

    print("\n" + "=" * 55)
    print("1. DATASET OVERVIEW")
    print("=" * 55)

    total = len(df)
    fraud = int(df["Class"].sum())
    legitimate = total - fraud

    print("Total transactions:", total)
    print("Legitimate transactions:", legitimate)
    print("Fraudulent transactions:", fraud)

    print(
        f"Overall fraud rate: {df['Class'].mean() * 100:.2f}%"
    )

    print(
        "Date range:",
        df["timestamp"].min(),
        "to",
        df["timestamp"].max()
    )


# ============================================================
# BINARY BEHAVIORAL FEATURE ANALYSIS
# ============================================================

def analyze_binary_feature(
    df,
    feature,
    title,
    filename,
    applicable_types=None
):

    print(f"\nAnalyzing {feature}...")

    data = df.copy()

    if applicable_types is not None:
        data = data[
            data["transaction_type"].isin(applicable_types)
        ].copy()

    summary = calculate_fraud_summary(data, feature)

    print(summary.to_string(index=False))

    summary.to_csv(
        REPORT_DIR / f"{feature}_report.csv",
        index=False
    )

    plot_fraud_rates(
        summary,
        feature,
        title,
        filename
    )

    return summary


# ============================================================
# PERSONALIZED SPENDING ANALYSIS
# ============================================================

def analyze_amount_deviation(df):

    print("\n" + "=" * 55)
    print("2. PERSONALIZED AMOUNT DEVIATION ANALYSIS")
    print("=" * 55)

    data = df.copy()

    bins = [-np.inf, 1, 2, 5, 10, np.inf]

    labels = [
        "Below 1x",
        "1x - 2x",
        "2x - 5x",
        "5x - 10x",
        "Above 10x"
    ]

    data["amount_risk_group"] = pd.cut(
        data["amount_deviation_ratio"],
        bins=bins,
        labels=labels,
        include_lowest=True
    )

    # Missing history is a separate group.
    data["amount_risk_group"] = (
        data["amount_risk_group"]
        .cat.add_categories(["No History"])
        .fillna("No History")
    )

    summary = calculate_fraud_summary(
        data,
        "amount_risk_group"
    )

    print(summary.to_string(index=False))

    summary.to_csv(
        REPORT_DIR / "amount_deviation_report.csv",
        index=False
    )

    plot_fraud_rates(
        summary,
        "amount_risk_group",
        "Fraud Rate by Personalized Spending Deviation",
        "amount_deviation_risk.png"
    )

    return summary


# ============================================================
# LOCATION-BASED FRAUD ANALYSIS
# ============================================================

def analyze_location_risk(df):

    print("\n" + "=" * 55)
    print("3. LOCATION-BASED FRAUD ANALYSIS")
    print("=" * 55)

    data = df.copy()

    bins = [-np.inf, 10, 50, 200, 1000, np.inf]

    labels = [
        "0-10 km",
        "10-50 km",
        "50-200 km",
        "200-1000 km",
        "1000+ km"
    ]

    data["distance_group"] = pd.cut(
        data["distance_from_home_km"],
        bins=bins,
        labels=labels
    )

    summary = calculate_fraud_summary(
        data,
        "distance_group"
    )

    print(summary.to_string(index=False))

    summary.to_csv(
        REPORT_DIR / "location_risk_report.csv",
        index=False
    )

    plot_fraud_rates(
        summary,
        "distance_group",
        "Fraud Rate by Distance from Registered Location",
        "location_fraud_risk.png"
    )

    return summary


# ============================================================
# FRAUD TYPE ANALYSIS
# ============================================================

def analyze_fraud_types(df):

    print("\n" + "=" * 55)
    print("4. FRAUD TYPE ANALYSIS")
    print("=" * 55)

    fraud_df = df[df["Class"] == 1].copy()

    summary = (
        fraud_df["fraud_type"]
        .value_counts()
        .rename_axis("fraud_type")
        .reset_index(name="fraud_cases")
    )

    print(summary.to_string(index=False))

    summary.to_csv(
        REPORT_DIR / "fraud_type_report.csv",
        index=False
    )

    fig, ax = plt.subplots(figsize=(9, 5))

    bars = ax.bar(
        summary["fraud_type"],
        summary["fraud_cases"],
        color=[
            COLORS["red"],
            COLORS["purple"],
            COLORS["orange"]
        ][:len(summary)]
    )

    for bar in bars:
        ax.text(
            bar.get_x() + bar.get_width() / 2,
            bar.get_height() + 8,
            str(int(bar.get_height())),
            ha="center",
            fontweight="bold"
        )

    ax.set_ylim(
        0,
        max(summary["fraud_cases"].max() * 1.2, 1)
    )

    format_chart(
        ax,
        "Fraud Cases by Fraud Type",
        "Fraud Type",
        "Number of Fraud Cases"
    )

    save_chart("fraud_types_intelligence.png")

    # Compare behavior within each fraud category.
    indicators = [
        "device_change",
        "unusual_transaction_time",
        "new_merchant_for_customer",
        "new_payee"
    ]

    behavioral_summary = (
        fraud_df.groupby("fraud_type")[indicators]
        .mean()
        .mul(100)
        .round(2)
    )

    print("\nPercentage of fraud cases with each indicator:")
    print(behavioral_summary.to_string())

    behavioral_summary.to_csv(
        REPORT_DIR / "fraud_type_behavior_report.csv"
    )

    return summary


# ============================================================
# COMBINED BEHAVIORAL FLAGS
# ============================================================

def analyze_combined_risk(df):

    print("\n" + "=" * 55)
    print("5. COMBINED BEHAVIORAL ANALYSIS")
    print("=" * 55)

    data = df.copy()

    # Exploratory count, NOT a validated risk score.
    # Missing amount history does not count as a flag.
    data["behavioral_flags"] = (
        data["device_change"]
        + data["unusual_transaction_time"]
        + data["new_merchant_for_customer"]
        + data["new_payee"]
        + (
            data["distance_from_home_km"] > 200
        ).astype(int)
        + (
            data["amount_deviation_ratio"] > 5
        ).fillna(False).astype(int)
    )

    summary = calculate_fraud_summary(
        data,
        "behavioral_flags"
    )

    print(summary.to_string(index=False))

    summary.to_csv(
        REPORT_DIR / "combined_behavioral_report.csv",
        index=False
    )

    plot_fraud_rates(
        summary,
        "behavioral_flags",
        "Fraud Rate by Number of Behavioral Flags",
        "combined_behavioral_risk.png"
    )

    return summary


# ============================================================
# SUSPICIOUS RELATIONSHIP / SYNTHETIC DATA AUDIT
# ============================================================

def detect_suspicious_patterns(df):

    print("\n" + "=" * 55)
    print("6. SYNTHETIC DATA QUALITY AUDIT")
    print("=" * 55)

    indicators = [
        "device_change",
        "unusual_transaction_time",
        "new_merchant_for_customer",
        "new_payee"
    ]

    warnings = []

    for feature in indicators:

        summary = calculate_fraud_summary(
            df, feature
        )

        for _, row in summary.iterrows():

            count = int(row["transactions"])
            rate = float(row["fraud_rate"])

            if count >= 30 and (
                rate >= 99 or rate <= 0.01
            ):
                warnings.append({
                    "feature": feature,
                    "group": str(row[feature]),
                    "transactions": count,
                    "fraud_rate": rate,
                    "warning": "Near-perfect class separation"
                })

    # Audit distance groups as well.
    distance_data = df.copy()

    distance_data["distance_group"] = pd.cut(
        distance_data["distance_from_home_km"],
        bins=[-np.inf, 10, 50, 200, 1000, np.inf],
        labels=[
            "0-10 km",
            "10-50 km",
            "50-200 km",
            "200-1000 km",
            "1000+ km"
        ]
    )

    distance_summary = calculate_fraud_summary(
        distance_data,
        "distance_group"
    )

    for _, row in distance_summary.iterrows():

        count = int(row["transactions"])
        rate = float(row["fraud_rate"])

        if count >= 30 and (
            rate >= 99 or rate <= 0.01
        ):
            warnings.append({
                "feature": "distance_group",
                "group": str(row["distance_group"]),
                "transactions": count,
                "fraud_rate": rate,
                "warning": "Near-perfect class separation"
            })

    warning_df = pd.DataFrame(
        warnings,
        columns=[
            "feature",
            "group",
            "transactions",
            "fraud_rate",
            "warning"
        ]
    )

    if warning_df.empty:
        print(
            "No near-perfect relationships detected "
            "by the current audit rules."
        )
    else:
        print("\nPotential synthetic-data shortcuts:")
        print(warning_df.to_string(index=False))

    warning_df.to_csv(
        REPORT_DIR / "synthetic_data_warnings.csv",
        index=False
    )

    print(
        "\nNote: These warnings are indicators, "
        "not proof of data leakage."
    )

    return warning_df


# ============================================================
# CHRONOLOGICAL TRAIN / TEST PREPARATION
# ============================================================

def prepare_time_based_split(df):

    print("\n" + "=" * 55)
    print("7. TIME-BASED DATASET SPLIT")
    print("=" * 55)

    # 80% earliest records for training,
    # 20% latest records for testing.
    # Do not split identical timestamps across sets.
    data = df.sort_values(
        ["timestamp", "transaction_id"],
        kind="stable"
    ).reset_index(drop=True)

    target_index = int(len(data) * 0.8)

    if target_index <= 0 or target_index >= len(data):
        raise ValueError(
            "Not enough records for chronological splitting"
        )

    cutoff_time = data.loc[
        target_index, "timestamp"
    ]

    train_df = data[
        data["timestamp"] < cutoff_time
    ].copy()

    test_df = data[
        data["timestamp"] >= cutoff_time
    ].copy()

    if train_df.empty or test_df.empty:
        raise ValueError(
            "Unable to create nonempty time-based splits"
        )

    train_path = DATA_DIR / "train_data.csv"
    test_path = DATA_DIR / "test_data.csv"

    train_df.to_csv(train_path, index=False)
    test_df.to_csv(test_path, index=False)

    print("Training records:", len(train_df))
    print("Testing records:", len(test_df))

    print(
        "Training fraud rate:",
        f"{train_df['Class'].mean() * 100:.2f}%"
    )

    print(
        "Testing fraud rate:",
        f"{test_df['Class'].mean() * 100:.2f}%"
    )

    print("Training ends:", train_df["timestamp"].max())
    print("Testing begins:", test_df["timestamp"].min())

    print("\nFiles saved:")
    print(train_path)
    print(test_path)

    return train_df, test_df


# ============================================================
# RETROSPECTIVE DRIFT MONITORING (PSI)
# ============================================================

def chronological_split(df, fraction=0.8):
    data = df.sort_values(['timestamp', 'transaction_id'], kind='stable').reset_index(drop=True)
    if len(data) < 2:
        raise ValueError('Not enough records for chronological splitting')
    target_index = int(len(data) * fraction)
    if not 0 < target_index < len(data):
        raise ValueError('Not enough records for chronological splitting')
    cutoff = data.loc[target_index, 'timestamp']
    reference = data[data['timestamp'] < cutoff].copy()
    current = data[data['timestamp'] >= cutoff].copy()
    if reference.empty or current.empty:
        raise ValueError('Unable to create nonempty chronological groups')
    return reference, current


DRIFT_FEATURES = {
    'amount': 'numeric',
    'distance_from_home_km': 'numeric',
    'amount_deviation_ratio': 'numeric',
    'device_change': 'categorical',
    'unusual_transaction_time': 'categorical',
    'new_merchant_for_customer': 'categorical',
    'new_payee': 'categorical',
}


def _psi_from_counts(reference_counts, current_counts):
    ref = np.asarray(reference_counts, dtype=float)
    cur = np.asarray(current_counts, dtype=float)
    if ref.sum() <= 0 or cur.sum() <= 0:
        raise ValueError('Both periods must contain observations')
    # Add a small pseudocount to every group and renormalize.
    # This preserves a valid probability distribution and avoids log(0).
    epsilon = 1e-6
    ref_p = (ref / ref.sum() + epsilon)
    cur_p = (cur / cur.sum() + epsilon)
    ref_p /= ref_p.sum()
    cur_p /= cur_p.sum()
    contributions = (cur_p - ref_p) * np.log(cur_p / ref_p)
    return float(contributions.sum()), ref_p, cur_p, contributions


def _numeric_groups(reference, current, bins=10):
    ref = pd.to_numeric(reference, errors='coerce').replace([np.inf, -np.inf], np.nan)
    cur = pd.to_numeric(current, errors='coerce').replace([np.inf, -np.inf], np.nan)
    ref_values = ref.dropna().to_numpy(dtype=float)
    cur_values = cur.dropna().to_numpy(dtype=float)
    if len(ref_values) == 0:
        return None
    edges = np.unique(np.quantile(ref_values, np.linspace(0, 1, bins + 1)))
    if len(edges) == 1:
        constant = float(edges[0])
        ref_counts = np.array([(ref == constant).sum(),
                               ((ref != constant) & ref.notna()).sum(), ref.isna().sum()])
        cur_counts = np.array([(cur == constant).sum(),
                               ((cur != constant) & cur.notna()).sum(), cur.isna().sum()])
        labels = [f'Equal to {constant:g}', 'Other values', 'Missing / nonfinite']
    else:
        # Internal boundaries come from reference only. Searchsorted uses
        # fixed bins and handles values outside reference range correctly.
        boundaries = edges[1:-1]
        ref_bin = np.searchsorted(boundaries, ref_values, side='right')
        cur_bin = np.searchsorted(boundaries, cur_values, side='right')
        count = len(boundaries) + 1
        ref_counts = np.append(np.bincount(ref_bin, minlength=count), ref.isna().sum())
        cur_counts = np.append(np.bincount(cur_bin, minlength=count), cur.isna().sum())
        limits = [-np.inf, *boundaries.tolist(), np.inf]
        labels = [f'({limits[i]:g}, {limits[i+1]:g}]' for i in range(count)]
        labels.append('Missing / nonfinite')
    return ref_counts, cur_counts, labels


def _categorical_groups(reference, current):
    missing = '__MISSING__'
    ref = reference.astype('string').fillna(missing)
    cur = current.astype('string').fillna(missing)
    categories = sorted(set(ref.unique()) | set(cur.unique()))
    ref_counts = ref.value_counts().reindex(categories, fill_value=0).to_numpy()
    cur_counts = cur.value_counts().reindex(categories, fill_value=0).to_numpy()
    return ref_counts, cur_counts, categories


def calculate_psi(reference, current, feature_type='numeric', bins=10,
                  return_groups=False):
    if len(reference) == 0 or len(current) == 0:
        return (None, []) if return_groups else None
    if feature_type == 'categorical':
        ref_counts, cur_counts, labels = _categorical_groups(reference, current)
    elif feature_type == 'numeric':
        grouped = _numeric_groups(reference, current, bins=bins)
        if grouped is None:
            return (None, []) if return_groups else None
        ref_counts, cur_counts, labels = grouped
    else:
        raise ValueError("feature_type must be 'numeric' or 'categorical'")
    psi, ref_p, cur_p, contributions = _psi_from_counts(ref_counts, cur_counts)
    if not return_groups:
        return psi
    groups = [
        {'group': str(label), 'reference_count': int(ref_counts[i]),
         'current_count': int(cur_counts[i]),
         'reference_proportion': float(ref_p[i]),
         'current_proportion': float(cur_p[i]),
         'psi_contribution': float(contributions[i])}
        for i, label in enumerate(labels)
    ]
    return psi, groups


def classify_drift(psi):
    if psi is None or not np.isfinite(psi):
        return 'Not evaluated'
    if psi < 0.10:
        return 'Low'
    if psi < 0.25:
        return 'Moderate'
    return 'High'


def evaluate_feature_drift(reference_df, current_df, features=None):
    features = DRIFT_FEATURES if features is None else features
    results, group_rows = [], []
    for feature, feature_type in features.items():
        if feature not in reference_df.columns or feature not in current_df.columns:
            raise ValueError(f'Missing drift feature in reference/current data: {feature}')
        psi, groups = calculate_psi(reference_df[feature], current_df[feature],
                                    feature_type=feature_type, return_groups=True)
        results.append({'feature': feature, 'psi': round(psi, 6) if psi is not None else None,
                        'status': classify_drift(psi),
                        'reason': '' if psi is not None else 'No valid reference values'})
        for group in groups:
            group_rows.append({'feature': feature, **group})
    return pd.DataFrame(results), pd.DataFrame(group_rows)


def run_drift_monitoring():
    df = pd.read_csv(INPUT_PATH, usecols=["transaction_id", "timestamp", *DRIFT_FEATURES])
    df["timestamp"] = pd.to_datetime(df["timestamp"], errors="raise", utc=True)
    df = df.sort_values(["timestamp", "transaction_id"], kind="stable").reset_index(drop=True)
    reference_df, current_df = chronological_split(df)
    summary, details = evaluate_feature_drift(reference_df, current_df)
    report_path = REPORT_DIR / 'drift_report.csv'
    details_path = REPORT_DIR / 'drift_group_details.csv'
    metadata_path = REPORT_DIR / 'drift_metadata.json'
    summary.to_csv(report_path, index=False)
    details.to_csv(details_path, index=False)
    metadata = {
        'evaluated_at_utc': datetime.now(UTC).isoformat(),
        'analysis_type': 'retrospective_chronological_80_20',
        'reference_transactions': len(reference_df),
        'current_transactions': len(current_df),
        'reference_start': reference_df['timestamp'].min().isoformat(),
        'reference_end': reference_df['timestamp'].max().isoformat(),
        'current_start': current_df['timestamp'].min().isoformat(),
        'current_end': current_df['timestamp'].max().isoformat(),
        'psi_thresholds': {'moderate': 0.10, 'high': 0.25},
        'features_monitored': list(DRIFT_FEATURES),
        'note': 'Historical comparison only; not continuous live monitoring.'
    }
    metadata_path.write_text(json.dumps(metadata, indent=2), encoding='utf-8')
    print('\nFRAUDSHIELD DRIFT MONITORING')
    print(summary.to_string(index=False))
    print('\nReference transactions:', len(reference_df))
    print('Current transactions:', len(current_df))
    print('Reports saved:', report_path, details_path, metadata_path, sep='\n')
    return summary



# ============================================================
# MAIN INTELLIGENCE PIPELINE
# ============================================================

def run_intelligence():

    print("\n" + "=" * 55)
    print("FRAUDSHIELD - BEHAVIORAL FRAUD INTELLIGENCE")
    print("=" * 55)

    df = load_data()

    dataset_overview(df)

    print("\n" + "=" * 55)
    print("BEHAVIORAL INDICATOR ANALYSIS")
    print("=" * 55)

    analyze_binary_feature(
        df,
        "device_change",
        "Fraud Rate by Device Change",
        "device_change_risk.png"
    )

    analyze_binary_feature(
        df,
        "unusual_transaction_time",
        "Fraud Rate by Unusual Transaction Time",
        "unusual_time_risk.png"
    )

    # Only transactions with merchant IDs are applicable.
    merchant_df = df[df["merchant_id"].notna()].copy()

    analyze_binary_feature(
        merchant_df,
        "new_merchant_for_customer",
        "Fraud Rate by New Merchant",
        "new_merchant_risk.png"
    )

    # Only transactions with payee IDs are applicable.
    payee_df = df[df["payee_id"].notna()].copy()

    analyze_binary_feature(
        payee_df,
        "new_payee",
        "Fraud Rate by New Payee",
        "new_payee_risk.png"
    )

    analyze_amount_deviation(df)

    analyze_location_risk(df)

    analyze_fraud_types(df)

    analyze_combined_risk(df)

    detect_suspicious_patterns(df)

    prepare_time_based_split(df)

    print("\n" + "=" * 55)
    print("FRAUD INTELLIGENCE ANALYSIS COMPLETED!")
    print("=" * 55)

    print("\nReports and charts saved to:")
    print(REPORT_DIR)


if __name__ == "__main__":
    run_intelligence()
