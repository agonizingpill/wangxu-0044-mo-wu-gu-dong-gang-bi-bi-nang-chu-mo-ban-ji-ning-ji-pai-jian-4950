"""Learn groups of blot shapes and hue using Ward hierarchical agglomeration."""
from hashlib import sha256
import json

import numpy as np
from sklearn.cluster import AgglomerativeClustering
from sklearn.preprocessing import StandardScaler

from core.errors import DomainError


def cluster(rows, k):
    if len(rows) < max(6, k * 2):
        raise DomainError(409, "Clustering needs at least six observations and twice the cluster count")
    hue = np.deg2rad([float(row["tint_angle"]) for row in rows])
    values = np.column_stack((
        [float(row["density"]) for row in rows], np.sin(hue), np.cos(hue),
        [float(row["spread_mm"]) for row in rows], [float(row["edge_mm"]) for row in rows],
    ))
    if len(np.unique(values, axis=0)) < k:
        raise DomainError(409, "Too few distinct optical blot signatures for clustering")
    transformed = StandardScaler().fit_transform(values)
    estimator = AgglomerativeClustering(n_clusters=k, linkage="ward", compute_distances=True)
    labels = estimator.fit_predict(transformed)
    groups = []
    for label in set(labels):
        positions = np.where(labels == label)[0]
        groups.append({"median_spread_mm": round(float(np.median(values[positions, 3])), 4),
                       "speckles": [rows[ix]["code"] for ix in positions]})
    groups.sort(key=lambda group: (group["median_spread_mm"], group["speckles"][0]))
    return {
        "method": "agglomerative_ward", "samples": len(rows),
        "groups": [{"cluster": idx, **group} for idx, group in enumerate(groups, 1)],
        "last_merge_distance": round(float(estimator.distances_[-1]), 6),
        "training_sha256": sha256(json.dumps(rows, sort_keys=True, default=str).encode()).hexdigest(),
    }
