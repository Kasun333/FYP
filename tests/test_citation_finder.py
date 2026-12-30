"""Offline tests for finding cited cases in the judgment text."""

from unittest import TestCase

from pipeline.graph_extraction.citation_finder import join_numbers, printed_cases

LIST = """# SLLR-TEST | PERERA v. SILVA | Supreme Court

[page 1 | printed 16]
PERERA v. SILVA
The headnote ends here. Cases referred to :
1.
Gamaethige v. Siriwardene and Others [1988] 1 S.L.R. 384 (2)
Siriwardene u. Rodrigo [1986] 1 S.L.R. 384
3. Nakkuda Ali v. Jayaratne (1950) 51 NLR 45 7. 4.
Gallagher's case 366 U.S. 517.

[page 2 | printed 17]
5. Gamlath v. Neville Silva, SC Appl. No. 78/90 SC Minutes of
27.08.91 6. Fernando v. Jayaratna (1974) 78 NLR 123. D. S. Dias with A. Perera for the petitioner.
APPLICATION for relief for infringement of fundamental rights.
July 02nd 2010
In Neal v. Delaware (103 US p. 370) the rule was explained. Gamlath v. Neville Silva was not discussed.
The petitioner met Mr. Dias on 12 May 1990.
"""


class CitationFinderTests(TestCase):
    def test_list_and_text(self):
        found = printed_cases(LIST, "PERERA v. SILVA")
        self.assertEqual([case.title for case in found], [
            "Gamaethige v. Siriwardene and Others [1988] 1 S.L.R. 384",
            "Siriwardene v. Rodrigo [1986] 1 S.L.R. 384",
            "Nakkuda Ali v. Jayaratne (1950) 51 NLR 457",
            "Gallagher's case 366 U.S. 517",
            "Gamlath v. Neville Silva, SC Appl. No. 78/90 SC Minutes of 27.08.91",
            "Fernando v. Jayaratna (1974) 78 NLR 123",
            "Neal v. Delaware (103 US p. 370)",
        ])
        self.assertEqual(LIST[found[1].start:found[1].end], "Siriwardene u. Rodrigo [1986] 1 S.L.R. 384", "Quotes stay exact")

    def test_references_in_the_text_end_where_they_should(self):
        for text, expected in {
            "In Perera v Gamage SC FR 273/2018, SC Minutes of 18.04.2019, the petitioner complained": "Perera v Gamage SC FR 273/2018, SC Minutes of 18.04.2019",
            "Thus Reynolds v. United States [98 U.S. 145 (1878)] affirmed that belief": "Reynolds v. United States [98 U.S. 145 (1878)]",
            "Maharaj v. The Attorney-General [1979] A.C. 385, explained liability": "Maharaj v. The Attorney-General [1979] A.C. 385",
        }.items():
            with self.subTest(text):
                self.assertEqual([case.title for case in printed_cases(text, "A v. B")], [expected])

    def test_several_references_in_a_row(self):
        text = "Budhan Choudhry Vs State of Bihar AIR 1955 SC 191, Silva v Perera SC FR 50/2015, Dalmia Vs Justice Tendolkar AIR 1958 SC 538."
        self.assertEqual([case.title for case in printed_cases(text, "A v. B")], [
            "Budhan Choudhry Vs State of Bihar AIR 1955 SC 191", "Silva v Perera SC FR 50/2015",
            "Dalmia Vs Justice Tendolkar AIR 1958 SC 538"])
        text = ("[Coorey v Jayalath (2008) 2 Sri.L.R. 43, Alles v. Road Authority, (S.C.F.R. 448/2009, S.C.M. 22.02.2013)]; "
                "Dias v. Mendis and 8 Others, (2007) 2 Sri L R 33; Perera v. Silva [1988] 1 SLR 63")
        self.assertEqual([case.title for case in printed_cases(text, "A v. B")], [
            "Coorey v Jayalath (2008) 2 Sri.L.R. 43", "Alles v. Road Authority, (S.C.F.R. 448/2009, S.C.M. 22.02.2013)",
            "Dias v. Mendis and 8 Others, (2007) 2 Sri L R 33", "Perera v. Silva [1988] 1 SLR 63"])

    def test_judgment_without_citations(self):
        self.assertEqual(printed_cases("PERERA v. SILVA\nS.C. APPLICATION NO. 17/79\nArticle 22 (2) applies.", "PERERA v. SILVA"), [])

    def test_a_list_of_parties_is_not_a_list_of_cases(self):
        text = ("1. A. B. Perera, No. 22/1, Temple Road, Jaffna\n2. C. Silva, 186, Main Road, Kandy 10250\nPETITIONERS\nVs.\n"
                "1. K. Dias v. Office, 85/3, Colombo 07\nCounsel discussed the cases cited.\n3. M. Fernando, No. 199, Galle 80000")
        self.assertEqual(printed_cases(text, "PERERA v. DIAS"), [])

    def test_numbers_split_by_the_scan(self):
        for text, expected in {"(1 980) AC 5": "(1980) AC 5", "1 70 U.S. 189": "170 U.S. 189", "(1971) 40 2 US 415": "(1971) 402 US 415",
                               "AIR 1950 SC 1 24": "AIR 1950 SC 124", "[1988] 1 S.L.R. 384": "[1988] 1 S.L.R. 384",
                               "Minutes of 14.2.83": "Minutes of 14.2.83"}.items():
            with self.subTest(text):
                self.assertEqual(join_numbers(text), expected)
