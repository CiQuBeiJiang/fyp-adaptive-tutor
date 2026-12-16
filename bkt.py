"""Bayesian Knowledge Tracing：每个知识点一个"已掌握"概率。"""


def update(p, correct, params):
    """用一次观察（答对 / 答错）更新掌握概率 p，再加上这一步的学习机会。"""
    slip, guess, learn = params["p_slip"], params["p_guess"], params["p_learn"]
    if correct:
        posterior = p * (1 - slip) / (p * (1 - slip) + (1 - p) * guess)
    else:
        posterior = p * slip / (p * slip + (1 - p) * (1 - guess))
    return posterior + (1 - posterior) * learn


def update_all(mastery, evidence, params):
    """evidence 来自判题器的 kc_evidence，例如 {"KC3": 0}。返回新的 mastery（不改原字典）。"""
    new = dict(mastery)
    for kc, obs in evidence.items():
        new[kc] = update(new.get(kc, params["p_init"]), bool(obs), params)
    return new
