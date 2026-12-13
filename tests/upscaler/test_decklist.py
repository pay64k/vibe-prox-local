import unittest

from prox_local_core.upscaler.decklist import (
    DeckCard,
    DeckListError,
    basic_energy_variant,
    parse_decklist,
)


class DeckListTests(unittest.TestCase):
    def test_hs_basic_energy_variants_cover_all_energy_types(self) -> None:
        expected = (
            ("Grass", "HS", "115"),
            ("Fire", "HS", "116"),
            ("Water", "HS", "117"),
            ("Lightning", "HS", "118"),
            ("Psychic", "HS", "119"),
            ("Fighting", "HS", "120"),
            ("Darkness", "HS", "121"),
            ("Metal", "HS", "122"),
        )
        for name, set_code, number in expected:
            with self.subTest(name=name):
                card = basic_energy_variant(
                    DeckCard(3, f"Basic {name} Energy", "SVE", "1"),
                    "HS",
                )
                self.assertEqual(
                    card,
                    DeckCard(3, f"{name} Energy", set_code, number),
                )

    def test_full_bling_variants_use_per_energy_set_and_number(self) -> None:
        expected = (
            ("Grass", "FST", "283"),
            ("Fire", "FST", "284"),
            ("Water", "CRE", "231"),
            ("Lightning", "EVS", "235"),
            ("Psychic", "CRE", "232"),
            ("Fighting", "CRE", "233"),
            ("Darkness", "EVS", "236"),
            ("Metal", "EVS", "237"),
        )
        for name, set_code, number in expected:
            with self.subTest(name=name):
                card = basic_energy_variant(
                    DeckCard(2, f"Basic {name} Energy", "SVE", "1"),
                    "Full Bling",
                )
                self.assertEqual(
                    card,
                    DeckCard(2, f"{name} Energy", set_code, number),
                )

    def test_mega_evolution_variants_cover_all_energy_types(self) -> None:
        expected = (
            ("Grass", "1"),
            ("Fire", "2"),
            ("Water", "3"),
            ("Lightning", "4"),
            ("Psychic", "5"),
            ("Fighting", "6"),
            ("Darkness", "7"),
            ("Metal", "8"),
        )
        for name, number in expected:
            with self.subTest(name=name):
                card = basic_energy_variant(
                    DeckCard(2, f"Basic {name} Energy", "SVE", "9"),
                    "Mega Evolution",
                )
                self.assertEqual(
                    card,
                    DeckCard(2, f"{name} Energy", "MEE", number),
                )

    def test_scarlet_violet_variants_cover_all_energy_types(self) -> None:
        expected = (
            ("Grass", "9"),
            ("Fire", "10"),
            ("Water", "11"),
            ("Lightning", "12"),
            ("Psychic", "13"),
            ("Fighting", "14"),
            ("Darkness", "15"),
            ("Metal", "16"),
        )
        for name, number in expected:
            with self.subTest(name=name):
                card = basic_energy_variant(
                    DeckCard(2, f"Basic {name} Energy", "MEE", "1"),
                    "SVE",
                )
                self.assertEqual(
                    card,
                    DeckCard(2, f"{name} Energy", "SVE", number),
                )

    def test_basic_energy_variant_mapping_ignores_special_energies(self) -> None:
        special = DeckCard(1, "Special Darkness Energy", "PRE", "15")

        self.assertIs(basic_energy_variant(special, "HS"), special)

    def test_basic_energy_variant_mapping_accepts_abbreviated_filename_names(self) -> None:
        lightning = DeckCard(1, "Basic L Energy", "MEE", "4")

        self.assertEqual(
            basic_energy_variant(lightning, "HS"),
            DeckCard(1, "Lightning Energy", "HS", "118"),
        )

    def test_missing_energy_variant_keeps_the_decklist_card(self) -> None:
        card = DeckCard(2, "Basic Grass Energy", "SVE", "1")

        self.assertIs(basic_energy_variant(card, None), card)

    def test_normalizes_pr_sv_promo_set_code_to_svp(self) -> None:
        cards = parse_decklist("2 Promo Card PR-SV 12\n1 Promo Card SVP 012\n")

        self.assertEqual(cards, [DeckCard(3, "Promo Card", "SVP", "12")])

    def test_parses_limitless_sections_and_merges_duplicate_cards(self) -> None:
        cards = parse_decklist(
            "Pokémon: 6\n"
            "4 Duskull PRE 35\n"
            "2 duskull PRE 035\n"
            "Trainer: 2\n"
            "2 Ultra Ball MEG 131\n"
            "Energy: 0\n"
        )

        self.assertEqual(
            cards,
            [
                DeckCard(6, "Duskull", "PRE", "35"),
                DeckCard(2, "Ultra Ball", "MEG", "131"),
            ],
        )

    def test_rejects_malformed_rows_and_excessive_merged_quantity(self) -> None:
        with self.assertRaisesRegex(DeckListError, "Could not parse every"):
            parse_decklist("Pokémon: 4\nnot a card row\n")

        with self.assertRaisesRegex(DeckListError, "combined quantity"):
            parse_decklist("50 Duskull PRE 35\n50 Duskull PRE 35\n")

    def test_requires_at_least_one_card_row(self) -> None:
        with self.assertRaisesRegex(DeckListError, "No card rows found"):
            parse_decklist("Pokémon: 0\n\n")


if __name__ == "__main__":
    unittest.main()
