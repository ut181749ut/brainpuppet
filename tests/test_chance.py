"""「偶然より当たっている」の判定が、試行が少ないときに甘くならない(二項分布で正確に数える)"""
import numpy as np
import pytest

from brainpuppet.classifier import BrainModel, chance_upper


def test_chance_upper_is_exact_binomial():
    # 2 択・10 回: 8 回当たりは偶然でも 5.5% 起きる。9 回(1.1%)で初めて「偶然ではない」
    u = chance_upper(10, 0.5)
    assert not 8 / 10 > u and 9 / 10 > u
    # 3 択・12 回: 8 回から
    u = chance_upper(12, 1 / 3)
    assert not 7 / 12 > u and 8 / 12 > u
    # 試行が少なすぎると、全部当てても「偶然ではない」とは言えない
    assert chance_upper(3, 0.5) == 1.0 and chance_upper(0, 0.5) == 1.0
    # 多いときは正規近似とほぼ同じ
    assert abs(chance_upper(1000, 0.5) - (0.5 + 1.645 * 0.5 / 1000 ** 0.5)) < 0.005


def test_fit_rejects_empty_class():
    X = np.random.default_rng(0).normal(size=(6, 4))
    with pytest.raises(ValueError):
        BrainModel(["a", "b", "c"], 1.0).fit(X, np.array([0, 0, 0, 1, 1, 1]))


def test_cross_validate_survives_single_trial_class():
    rng = np.random.default_rng(0)
    X = rng.normal(size=(9, 4))
    y = np.array([0, 0, 0, 0, 0, 0, 1, 1, 1])
    g = np.array([0, 0, 0, 1, 1, 1, 2, 2, 2])          # クラス 1 は 1 回分しかない
    cv = BrainModel(["a", "b"], 1.0).cross_validate(X, y, g)
    assert cv.n_trials == 3 and np.isfinite(cv.trial_accuracy) and not cv.meaningful
