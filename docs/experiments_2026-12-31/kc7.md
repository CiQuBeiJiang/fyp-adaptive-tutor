种子 [1, 2, 3, 4, 5, 6, 7, 8]，每种水平 30 人（共 90 人），nlm = no_learner_model

| 设置 | all_mastered full / nlm | hit_limit full / nlm | bkt_mae full / nlm | bkt_mae_no_kc7 full / nlm | help_ok full / nlm | under_help full / nlm | 差距 all_mastered |
|---|---|---|---|---|---|---|---|
| KC7 修正前（旧） | 0.915 / 0.775 | 0.169 / 0.506 | 0.133 / 0.156 | 0.030 / 0.052 | 0.753 / 0.635 | 0.131 / 0.266 | +0.140 |
| KC7 修正后 | 0.915 / 0.775 | 0.174 / 0.506 | 0.026 / 0.045 | 0.031 / 0.052 | 0.763 / 0.635 | 0.130 / 0.266 | +0.140 |
