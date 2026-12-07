
Reading of the vote table. "First-choice" = the vote of a bin's most probable charge, "second-choice"
= the vote of its runner-up (`decode.accumulate_mass_histogram`); p is the network's probability of
the voting charge; "background p" is the network's background-class probability on the voting
bins. In all three cases 95.6-99.2 % of the row's vote weight is first-choice, every state z = 5-12
has at least five first-choice votes, and the few second-choice votes sit on bins whose first
choice is a high charge (z = 15-59: a reading of the same peaks as another species' harmonics),
never z = 1. Rule A in TOF mode therefore casts every vote that base casts for this mass
("cast under A" column: all), and `state_min_top1` keeps all eight states. Measured directly: under
A the candidate in GW5 run 7 is detected at 8130.04 Da with states z = 5-12 and score 908.0, the
same three numbers as under base, and the template fit accepts it at 8130.09 Da in both.

One caution for A+bg50 (not run on the RDa set): 45 % (GW5, run 7), 22 % (GC5, run 6) and 50 % (GC5,
run 7) of the row's vote weight lies on bins with background p >= 0.5. A background cut at 0.5
would halve its score in run 7; whether the candidate survives that was not measured.

### 7.3 Which part of A removes it

Runs of the single parts (t0: `vote_top2_after_z1 = 0` alone; s1: `state_min_top1` alone) and of the
screened variants on the two runs (`tools/screen.py`; "folded" = no species of its own, the
8086.7 Da species carries "adduct forms reported apart counted with it: +2Na"; the species count of
the run in brackets):

