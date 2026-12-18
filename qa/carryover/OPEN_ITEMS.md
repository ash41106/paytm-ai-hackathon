# Items carried over from passed features (fix when the owning feature is worked on)
- [F5 KFS/multi-lender] `kfs_engine.py:39-41`: the seasonal lender lowers the bar to 580 and multiplies the limit by 1.21 (Priya is offered ₹80K vs her ₹65K policy limit). Cap offers at the policy limit and the 600 cut-off.
- [F1 polish] `scorecard_ml.py _synthetic`: step cliffs inside the fraud-signal no-penalty zone (round 3%→10% costs -22; reciprocity 15%→20% costs -102). Smooth them.
- [F1 polish] Show "Clean transaction pattern" as a pass check; explain or re-anchor the base score of 596.
- [F3 Flex-EDI] Ramesh's default Flex 13% (₹710/day) costs more than his fixed EDI (₹704/day).
