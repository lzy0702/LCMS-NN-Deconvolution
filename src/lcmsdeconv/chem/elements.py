"""Element and isotope data.

Masses and abundances follow the IUPAC/NIST 2013 compilation (Meija et al., Pure Appl. Chem.
2016). Only the isotopes relevant to organic, bio- and synthetic polymers are listed.
"""

from __future__ import annotations

from dataclasses import dataclass

PROTON_MASS = 1.00727646688
ELECTRON_MASS = 0.000548579909
NEUTRON_MASS = 1.00866491588
C13_C12_DIFF = 1.0033548378
#: Mean spacing between successive isotopologue centroids of a peptide-like composition.
AVERAGINE_ISOTOPE_SPACING = 1.00235


@dataclass(frozen=True)
class Isotope:
    mass: float
    abundance: float


ISOTOPES: dict[str, tuple[Isotope, ...]] = {
    "H": (Isotope(1.00782503223, 0.999885), Isotope(2.01410177812, 0.000115)),
    "D": (Isotope(2.01410177812, 1.0),),
    "C": (Isotope(12.0, 0.9893), Isotope(13.00335483507, 0.0107)),
    "N": (Isotope(14.00307400443, 0.99636), Isotope(15.00010889888, 0.00364)),
    "O": (
        Isotope(15.99491461957, 0.99757),
        Isotope(16.99913175650, 0.00038),
        Isotope(17.99915961286, 0.00205),
    ),
    "S": (
        Isotope(31.9720711744, 0.9499),
        Isotope(32.9714589098, 0.0075),
        Isotope(33.967867004, 0.0425),
        Isotope(35.96708071, 0.0001),
    ),
    "P": (Isotope(30.97376199842, 1.0),),
    "F": (Isotope(18.99840316273, 1.0),),
    "Cl": (Isotope(34.968852682, 0.7576), Isotope(36.965902602, 0.2424)),
    "Br": (Isotope(78.9183376, 0.5069), Isotope(80.9162897, 0.4931)),
    "I": (Isotope(126.9044719, 1.0),),
    "Na": (Isotope(22.9897692820, 1.0),),
    "K": (
        Isotope(38.9637064864, 0.932581),
        Isotope(39.963998166, 0.000117),
        Isotope(40.9618252579, 0.067302),
    ),
    "Li": (Isotope(6.0151228874, 0.0759), Isotope(7.0160034366, 0.9241)),
    "Si": (
        Isotope(27.97692653465, 0.92223),
        Isotope(28.97649466490, 0.04685),
        Isotope(29.973770136, 0.03092),
    ),
    "Se": (
        Isotope(73.922475934, 0.0089),
        Isotope(75.919213704, 0.0937),
        Isotope(76.919914154, 0.0763),
        Isotope(77.91730928, 0.2377),
        Isotope(79.9165218, 0.4961),
        Isotope(81.9166995, 0.0873),
    ),
    "Fe": (
        Isotope(53.93960899, 0.05845),
        Isotope(55.93493633, 0.91754),
        Isotope(56.93539284, 0.02119),
        Isotope(57.93327443, 0.00282),
    ),
    "Ca": (
        Isotope(39.962590863, 0.96941),
        Isotope(41.95861783, 0.00647),
        Isotope(42.95876644, 0.00135),
        Isotope(43.95548156, 0.02086),
        Isotope(45.9536890, 0.00004),
        Isotope(47.95252276, 0.00187),
    ),
    "Mg": (
        Isotope(23.985041697, 0.7899),
        Isotope(24.985836976, 0.1000),
        Isotope(25.982592968, 0.1101),
    ),
    "Zn": (
        Isotope(63.92914201, 0.4917),
        Isotope(65.92603381, 0.2773),
        Isotope(66.92712775, 0.0404),
        Isotope(67.92484455, 0.1845),
        Isotope(69.9253192, 0.0061),
    ),
    "Cu": (Isotope(62.92959772, 0.6915), Isotope(64.92778970, 0.3085)),
    "B": (Isotope(10.01293695, 0.199), Isotope(11.00930536, 0.801)),
    "Mn": (Isotope(54.93804391, 1.0),),
    "Co": (Isotope(58.93319429, 1.0),),
    "Ni": (
        Isotope(57.93534241, 0.68077),
        Isotope(59.93078588, 0.26223),
        Isotope(60.93105557, 0.011399),
        Isotope(61.92834537, 0.036346),
        Isotope(63.92796682, 0.009255),
    ),
    "Pt": (
        Isotope(189.9599297, 0.00012),
        Isotope(191.9610387, 0.00782),
        Isotope(193.9626809, 0.3286),
        Isotope(194.9647917, 0.3378),
        Isotope(195.96495209, 0.2521),
        Isotope(197.9678949, 0.07356),
    ),
    # the metals of catalysts and reagents a synthesis intermediate can carry
    "Al": (Isotope(26.98153841, 1.0),),
    "Ti": (
        Isotope(45.95262772, 0.0825),
        Isotope(46.95175879, 0.0744),
        Isotope(47.94794198, 0.7372),
        Isotope(48.94786568, 0.0541),
        Isotope(49.94478689, 0.0518),
    ),
    "Cr": (
        Isotope(49.94604183, 0.04345),
        Isotope(51.94050623, 0.83789),
        Isotope(52.94064815, 0.09501),
        Isotope(53.93887916, 0.02365),
    ),
    "Mo": (
        Isotope(91.90680796, 0.1453),
        Isotope(93.9050849, 0.0915),
        Isotope(94.90583877, 0.1584),
        Isotope(95.90467612, 0.1667),
        Isotope(96.90601812, 0.0960),
        Isotope(97.90540482, 0.2439),
        Isotope(99.9074718, 0.0982),
    ),
    "Ru": (
        Isotope(95.90759025, 0.0554),
        Isotope(97.9052868, 0.0187),
        Isotope(98.9059341, 0.1276),
        Isotope(99.9042143, 0.1260),
        Isotope(100.9055769, 0.1706),
        Isotope(101.9043441, 0.3155),
        Isotope(103.9054275, 0.1862),
    ),
    "Rh": (Isotope(102.9054980, 1.0),),
    "Pd": (
        Isotope(101.9056022, 0.0102),
        Isotope(103.9040305, 0.1114),
        Isotope(104.9050796, 0.2233),
        Isotope(105.9034804, 0.2733),
        Isotope(107.9038916, 0.2646),
        Isotope(109.9051722, 0.1172),
    ),
    "Ag": (Isotope(106.9050916, 0.51839), Isotope(108.9047553, 0.48161)),
    "Sn": (
        Isotope(111.9048239, 0.0097),
        Isotope(113.9027827, 0.0066),
        Isotope(114.903344699, 0.0034),
        Isotope(115.9017428, 0.1454),
        Isotope(116.902954, 0.0768),
        Isotope(117.9016066, 0.2422),
        Isotope(118.9033111, 0.0859),
        Isotope(119.9022016, 0.3258),
        Isotope(121.9034438, 0.0463),
        Isotope(123.9052766, 0.0579),
    ),
    "Os": (
        Isotope(183.9524885, 0.0002),
        Isotope(185.953835, 0.0159),
        Isotope(186.9557474, 0.0196),
        Isotope(187.9558352, 0.1324),
        Isotope(188.9581442, 0.1615),
        Isotope(189.9584437, 0.2626),
        Isotope(191.961477, 0.4078),
    ),
    "Ir": (Isotope(190.9605893, 0.373), Isotope(192.9629216, 0.627)),
    "Au": (Isotope(196.96656879, 1.0),),
    "Gd": (
        Isotope(151.9197995, 0.0020),
        Isotope(153.9208741, 0.0218),
        Isotope(154.9226305, 0.1480),
        Isotope(155.9221312, 0.2047),
        Isotope(156.9239686, 0.1565),
        Isotope(157.9241123, 0.2484),
        Isotope(159.9270624, 0.2186),
    ),
}


def monoisotopic_mass(element: str) -> float:
    """Mass of the most abundant isotope (the conventional 'monoisotopic' mass)."""
    isos = ISOTOPES[element]
    return max(isos, key=lambda i: i.abundance).mass


def lightest_mass(element: str) -> float:
    return min(i.mass for i in ISOTOPES[element])


def average_mass(element: str) -> float:
    isos = ISOTOPES[element]
    return sum(i.mass * i.abundance for i in isos) / sum(i.abundance for i in isos)


def known_elements() -> list[str]:
    return sorted(ISOTOPES)
