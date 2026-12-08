import unittest

from app.core.normalize import (Kind, Lexicon, int_to_words, money_to_words, number_to_words,
                                phone_to_words, segment, to_bracket_markup, to_segments)


def kinds(text, **kw):
    return [(s.kind.value, s.text) for s in segment(text, **kw) if s.kind != Kind.GAP]


class NumberWordTests(unittest.TestCase):
    def test_integers(self):
        self.assertEqual(int_to_words(0), "zero")
        self.assertEqual(int_to_words(20), "twenty")
        self.assertEqual(int_to_words(21), "twenty-one")
        self.assertEqual(int_to_words(105), "one hundred and five")
        self.assertEqual(int_to_words(1234), "one thousand two hundred and thirty-four")
        self.assertEqual(int_to_words(1005), "one thousand and five")
        self.assertEqual(int_to_words(2_500_000), "two million five hundred thousand")

    def test_number_text(self):
        self.assertEqual(number_to_words("1,234"), "one thousand two hundred and thirty-four")
        self.assertEqual(number_to_words("3.5"), "three point five")

    def test_phone_grouping(self):
        self.assertEqual(phone_to_words("0551278112"),
                         "zero five five, one two seven, eight one one two")
        self.assertTrue(phone_to_words("+233551278112").startswith("plus two three three"))

    def test_phone_keeps_written_grouping(self):
        self.assertEqual(phone_to_words("0244 123 456"), "zero two four four, one two three, four five six")
        self.assertEqual(phone_to_words("+233 24 412 3456"),
                         "plus two three three, two four, four one two, three four five six")

    def test_money(self):
        self.assertEqual(money_to_words("GH₵20"), "twenty cedis")
        self.assertEqual(money_to_words("₵1"), "one cedi")
        self.assertEqual(money_to_words("GHS 15.50"), "fifteen cedis, fifty pesewas")


class SegmentTests(unittest.TestCase):
    def test_phone_number_is_phone_not_number(self):
        self.assertEqual(kinds("frɛ me wɔ 0551278112"),
                         [("native", "frɛ me wɔ"), ("phone", "0551278112")])

    def test_phone_with_spaces_and_plus(self):
        self.assertEqual(kinds("frɛ 0244 123 456")[-1], ("phone", "0244 123 456"))
        self.assertEqual(kinds("frɛ me +233 24 412 3456")[-1], ("phone", "+233 24 412 3456"))

    def test_bare_cedi_sign(self):
        self.assertEqual(kinds("Ɛyɛ ₵20")[-1], ("money", "₵20"))

    def test_digit_list_gives_separate_numbers(self):
        self.assertEqual([k for k, _ in kinds("1,2,3,4,5,5,6")], ["number"] * 7)

    def test_thousands_separator_is_one_number(self):
        self.assertEqual(kinds("1,234"), [("number", "1,234")])

    def test_money(self):
        self.assertEqual(kinds("Ne boɔ yɛ GH₵20")[-1], ("money", "GH₵20"))

    def test_english_words_inside_twi(self):
        got = kinds("Me de wu phone ɛne wu laptop nu bɛ kɔ fie ɔkyena")
        self.assertIn(("english", "phone"), got)
        self.assertIn(("english", "laptop"), got)
        self.assertNotIn("english", [k for k, t in got if t not in ("phone", "laptop")])

    def test_function_words_follow_english_neighbours(self):
        got = kinds("Mepɛ sɛ mesua University of Ghana")
        self.assertIn(("english", "University of"), got)  # 'of' joins the English run

    def test_short_twi_words_are_not_english(self):
        # 'me', 'no', 'to', 'do' are Twi words that also exist in English
        got = kinds("me no to do")
        self.assertEqual([k for k, _ in got], ["native"])

    def test_ghanaian_place_names_stay_native(self):
        got = kinds("Me kɔ Kumasi")
        self.assertEqual([k for k, _ in got], ["native"])

    def test_unknown_capitalised_name_policy(self):
        text = "Me kɔ Vienna"
        self.assertEqual([k for k, _ in kinds(text)], ["native"])
        self.assertIn(("english", "Vienna"), kinds(text, name_policy="english"))

    def test_sentence_initial_capital_is_not_a_name(self):
        self.assertEqual(segment("Ɛte sɛn?")[0].kind, Kind.NATIVE)
        # "Hello" is English by the word list even at sentence start
        self.assertEqual(kinds("Hello")[0][0], "english")

    def test_acronym_is_english(self):
        self.assertIn(("english", "MTN"), kinds("Me de MTN"))

    def test_custom_lexicon(self):
        lex = Lexicon()
        lex.english.add("chale")
        self.assertIn(("english", "chale"), kinds("Me di chale", lex=lex))


class WordLanguageTests(unittest.TestCase):
    def setUp(self):
        import os, tempfile
        self.dir = tempfile.mkdtemp()
        self.eng = os.path.join(self.dir, "en.txt")
        self.nat = os.path.join(self.dir, "tw.txt")
        with open(self.eng, "w", encoding="utf-8") as f:
            f.write("mall\nvienna\nbrake\nschool\nbras\nate\n")
        with open(self.nat, "w", encoding="utf-8") as f:
            f.write("Bras ne brake\n")

    def test_capitals_do_not_decide_language(self):
        self.assertEqual(kinds("Mepɛ")[0][0], "native")        # capitalised Twi word stays Twi
        self.assertEqual(kinds("Laptop")[0][0], "english")     # capitalised English word is English
        self.assertEqual(kinds("laptop")[0][0], "english")

    def test_loose_dictionary_catches_unlisted_english(self):
        lex = Lexicon.from_files(english_path=self.eng)
        got = kinds("Me kɔ Accra Mall", lex=lex)
        self.assertIn(("english", "Mall"), got)
        self.assertEqual(kinds("Me kɔ Accra Mall")[-1][0], "native")  # without the dictionary

    def test_native_corpus_beats_dictionary(self):
        lex = Lexicon.from_files(english_path=self.eng, native_path=self.nat)
        self.assertEqual(kinds("bras", lex=lex)[0][0], "native")
        self.assertEqual(kinds("school", lex=lex)[0][0], "english")

    def test_letters_outside_twi_spelling_mean_not_twi(self):
        self.assertEqual(kinds("Me kɔ Jamestown", language="tw")[-1], ("english", "Jamestown"))
        self.assertEqual(kinds("Me kɔ Jamestown")[-1][0], "native")   # rule off without a language
        self.assertEqual(kinds("Me ma wo akye", language="tw")[0][0], "native")

    def test_dictionary_ignores_short_words(self):
        lex = Lexicon.from_files(english_path=self.eng)
        self.assertNotIn("ate", lex.english_loose)       # 3 letters: too risky, a Twi word may match
        self.assertEqual(kinds("ate", lex=lex)[0][0], "native")


class NameTests(unittest.TestCase):
    def test_english_first_name_and_twi_day_name(self):
        got = kinds("Me din de Raphael Kwami", language="tw")
        self.assertEqual(got, [("native", "Me din de"), ("english", "Raphael"), ("native", "Kwami")])

    def test_english_word_names_read_as_english(self):
        for name in ("Mercy", "Gifty", "Comfort", "Emmanuel", "Mary"):
            self.assertEqual(kinds(f"Me din de {name}", language="tw")[-1], ("english", name), name)

    def test_twi_day_names_stay_twi(self):
        for name in ("Kofi", "Kwame", "Akosua", "Yaw", "Adwoa"):
            self.assertEqual(kinds(f"Me din de {name}", language="tw")[0][0], "native", name)

    def test_unlisted_name_with_english_spelling_is_english(self):
        self.assertEqual(kinds("Me din de Phyllis", language="tw")[-1], ("english", "Phyllis"))
        self.assertEqual(kinds("Me din de Thompson", language="tw")[-1], ("english", "Thompson"))

    def test_unlisted_name_without_a_cue_stays_native(self):
        self.assertEqual(kinds("Me din de Nana", language="tw")[0][0], "native")

    def test_twi_words_are_not_hit_by_spelling_rules(self):
        text = "Ɛte sɛn? Me ma wo akye. Me ho yɛ, medaase. Akwaaba. Meda wo ase pa ara"
        self.assertEqual({k for k, _ in kinds(text, language="tw")}, {"native"})


class RenderTests(unittest.TestCase):
    def test_segments_route_numbers_to_english(self):
        segs = to_segments(segment("frɛ me wɔ 0551278112"))
        self.assertEqual(segs[0][0], "native")
        self.assertEqual(segs[1], ("english", "zero five five, one two seven, eight one one two"))

    def test_list_of_numbers_reads_each_one(self):
        segs = to_segments(segment("1,2,3"))
        self.assertEqual(segs, [("english", "one, two, three")])

    def test_bracket_markup(self):
        out = to_bracket_markup(segment("Me de wu phone ɛne wu laptop"))
        self.assertIn("[phone]", out)
        self.assertIn("[laptop]", out)
        self.assertTrue(out.startswith("Me de wu "))

    def test_text_without_special_spans_is_unchanged(self):
        text = "Me ma wo akye"
        self.assertEqual(to_segments(segment(text)), [("native", text)])
        self.assertEqual(to_bracket_markup(segment(text)), text)

    def test_round_trip_keeps_all_text_for_plain_text(self):
        text = "Ɛte sɛn? Me ho yɛ, medaase."
        self.assertEqual("".join(t for _, t in to_segments(segment(text))), text)


if __name__ == "__main__":
    unittest.main()
