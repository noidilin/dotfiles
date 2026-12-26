"""Personal palette selection checks using scratch chezmoi sources, never live apply."""

import copy
import json
from pathlib import Path
import shutil
import subprocess
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[2]
HELPER = '{{ includeTemplate "theme-palettes" . }}'


@unittest.skipUnless(shutil.which('chezmoi'), 'chezmoi required for palette checks')
class ThemePaletteTests(unittest.TestCase):
    def setUp(self):
        self.temporary = tempfile.TemporaryDirectory(prefix='personal theme spaces ')
        self.addCleanup(self.temporary.cleanup)
        self.root = Path(self.temporary.name)
        self.source = self.root / 'source'
        for directory in ('.chezmoidata', '.chezmoitemplates'):
            shutil.copytree(ROOT / 'home' / directory, self.source / directory)
        config = self.root / 'config.json'
        config.write_text(json.dumps({'data': {'osId': 'darwin', 'archEnv': '', 'isWsl': False}}))
        self.command = ['chezmoi', '--source', str(self.source), '--destination', str(self.root / 'home'),
                        '--config', str(config), '--cache', str(self.root / 'cache'),
                        '--persistent-state', str(self.root / 'state.boltdb'),
                        '--refresh-externals=never', '--no-tty']
        self.snapshot = json.loads((self.source / '.chezmoidata/achroma.json').read_text())
        self.configured_selector = (self.source / '.chezmoidata/theme.yml').read_text()
        (self.source / '.chezmoidata/theme.yml').write_text('theme:\n  source: achroma\n')
        self.roles = sorted(self.snapshot['color']['achroma']['dark'])
        self.example = {variant: {role: f'#{index + offset:06x}'
                                 for index, role in enumerate(self.roles, 1)}
                        for variant, offset in (('dark', 0), ('light', 256))}

    def render(self, template):
        return subprocess.check_output([*self.command, 'execute-template', template])

    def select_example(self, palettes=None):
        (self.source / '.chezmoidata/example.json').write_text(json.dumps(
            {'color': {'example': self.example if palettes is None else palettes}}))
        (self.source / '.chezmoidata/theme.yml').write_text('theme:\n  source: example\n')

    def assert_invalid(self, data, message):
        # Pass an isolated object, not override-data: chezmoi's recursive merge
        # would otherwise hide intentionally missing fields using the real source.
        template = '{{ includeTemplate "theme-palettes" (' + json.dumps(json.dumps(data)) + ' | fromJson) }}'
        result = subprocess.run([*self.command, 'execute-template', template], capture_output=True, text=True)
        self.assertNotEqual(result.returncode, 0)
        self.assertIn(message, result.stderr)

    def assert_palette_ownership(self):
        owners = {}
        for path in sorted((self.source / '.chezmoidata').rglob('*')):
            parser = {'.json': 'fromJson', '.yml': 'fromYaml', '.yaml': 'fromYaml',
                      '.toml': 'fromToml'}.get(path.suffix)
            if not path.is_file() or parser is None:
                continue
            relative = path.relative_to(self.source).as_posix()
            template = '{{ include ' + json.dumps(relative) + ' | ' + parser + ' | toJson }}'
            document = json.loads(self.render(template))
            if not isinstance(document, dict):
                continue
            if 'achroma' in document:
                self.assertEqual(relative, '.chezmoidata/achroma.json',
                                 f'{relative}: Achroma release metadata is generated, not overridable')
            colors = document.get('color', {})
            self.assertIsInstance(colors, dict, f'{relative}: color must be a map')
            for source in colors:
                self.assertNotIn(source, owners,
                                 f'{source}: overlapping palette ownership: {owners.get(source)} and {relative}')
                if source == 'achroma':
                    self.assertEqual(relative, '.chezmoidata/achroma.json')
                owners[source] = relative
        return owners

    def test_achroma_source_matches_generated_palette_without_copy(self):
        self.assertEqual(json.loads(self.render(HELPER)), self.snapshot['color']['achroma'])
        self.assertEqual(len(self.roles), 66)
        self.assertEqual(self.roles, sorted(self.snapshot['color']['achroma']['light']))

    def test_explicit_alternate_source_does_not_depend_on_achroma_palette(self):
        self.select_example()
        (self.source / '.chezmoidata/achroma.json').unlink()
        self.assertEqual(json.loads(self.render(HELPER)), self.example)

    def test_alternate_provider_changes_all_personal_consumers_not_release_snapshot(self):
        paths = sorted(path for path in (ROOT / 'home').rglob('*.tmpl')
                       if 'includeTemplate "theme-palettes"' in path.read_text())
        self.assertTrue(paths, 'No personal theme consumers discovered')
        previous = {}
        for path in paths:
            with self.subTest(source=str(path.relative_to(ROOT)), palette='achroma'):
                previous[path] = subprocess.check_output([*self.command, 'execute-template', '-f', str(path)])
                self.assertTrue(previous[path].strip(), 'Consumer must render substantive output')
        snapshot_path = ROOT / 'home/dot_config/achroma/snapshot.json.tmpl'
        snapshot_before = subprocess.check_output([*self.command, 'execute-template', '-f', str(snapshot_path)])
        self.select_example()
        self.assertEqual(json.loads(self.render(HELPER)), self.example)
        for path in paths:
            with self.subTest(source=str(path.relative_to(ROOT))):
                alternate = subprocess.check_output([*self.command, 'execute-template', '-f', str(path)])
                self.assertTrue(alternate.strip(), 'Alternate palette must render substantive output')
                self.assertNotEqual(alternate, previous[path])
        self.assertEqual(subprocess.check_output([*self.command, 'execute-template', '-f', str(snapshot_path)]),
                         snapshot_before)
        self.assertEqual(json.loads(snapshot_before), self.snapshot)
        self.assertEqual(json.loads(self.render('{{ .color.achroma | toJson }}')), self.snapshot['color']['achroma'])
        direct_consumers = sorted(path for path in (ROOT / 'home').rglob('*.tmpl')
                                  if '.color.achroma' in path.read_text())
        self.assertEqual(direct_consumers, [snapshot_path])

    def test_invalid_selector_and_source_types_fail_without_fallback(self):
        cases = [
            ({}, 'theme: expected a map'),
            ({'theme': None}, 'theme: expected a map'),
            ({'theme': []}, 'theme: expected a map'),
            ({'theme': {}}, 'theme.source: expected a nonempty string'),
            ({'theme': {'source': 1}}, 'theme.source: expected a nonempty string'),
            ({'theme': {'source': True}}, 'theme.source: expected a nonempty string'),
            ({'theme': {'source': ''}}, 'theme.source: expected a nonempty string'),
            ({'theme': {'source': '  '}}, 'theme.source: expected a nonempty string'),
            ({'theme': {'source': 'example'}}, 'color: expected a map'),
            ({'theme': {'source': 'example'}, 'color': []}, 'color: expected a map'),
            ({'theme': {'source': 'missing'}, 'color': self.snapshot['color']}, 'unknown palette source'),
        ]
        for data, message in cases:
            with self.subTest(data=data):
                self.assert_invalid(data, message)
        for source in (None, [], 'dark', 42):
            with self.subTest(source=source):
                self.assert_invalid({'theme': {'source': 'example'}, 'color': {'example': source}},
                                    'expected dark and light palettes')

    def test_missing_extra_or_invalid_variants_fail(self):
        cases = [({}, 'exactly dark and light'),
                 ({'dark': self.example['dark']}, 'exactly dark and light'),
                 ({**self.example, 'extra': {}}, 'exactly dark and light'),
                 ({'dark': self.example['dark'], 'day': self.example['light']}, 'missing light palette'),
                 ({'night': self.example['dark'], 'light': self.example['light']}, 'missing dark palette')]
        cases += [({**self.example, variant: value}, 'expected a role map')
                  for variant in ('dark', 'light') for value in (None, [], '#000000', 1)]
        for palettes, message in cases:
            with self.subTest(palettes=palettes):
                self.assert_invalid({'theme': {'source': 'example'}, 'color': {'example': palettes}}, message)

    def test_every_required_role_and_extra_role_are_validated_in_both_variants(self):
        for variant in ('dark', 'light'):
            for role in self.roles:
                with self.subTest(variant=variant, role=role):
                    palettes = copy.deepcopy(self.example)
                    del palettes[variant][role]
                    self.assert_invalid({'theme': {'source': 'example'}, 'color': {'example': palettes}},
                                        'expected exactly 66 palette roles')
            palettes = copy.deepcopy(self.example)
            palettes[variant]['extra'] = '#000000'
            self.assert_invalid({'theme': {'source': 'example'}, 'color': {'example': palettes}},
                                'expected exactly 66 palette roles')
            palettes[variant].pop('base')
            self.assert_invalid({'theme': {'source': 'example'}, 'color': {'example': palettes}},
                                'missing role "base"')

    def test_invalid_colors_fail_in_both_variants(self):
        for variant in ('dark', 'light'):
            for value in (None, True, 1, [], {}, '#ABCDEF', '#fff', 'ffffff', '#gggggg',
                          '#12345678', '#123456\n', 'reset', ''):
                with self.subTest(variant=variant, value=value):
                    palettes = copy.deepcopy(self.example)
                    palettes[variant]['base'] = value
                    self.assert_invalid({'theme': {'source': 'example'}, 'color': {'example': palettes}},
                                        'expected lowercase #rrggbb')

    def test_unselected_source_is_not_validated_or_merged_into_selected_palette(self):
        self.select_example({'dark': {'base': 'invalid'}})
        (self.source / '.chezmoidata/theme.yml').write_text('theme:\n  source: achroma\n')
        self.assertEqual(json.loads(self.render(HELPER)), self.snapshot['color']['achroma'])
        (self.source / '.chezmoidata/theme.yml').write_text('theme:\n  source: example\n')
        result = subprocess.run([*self.command, 'execute-template', HELPER], capture_output=True, text=True)
        self.assertNotEqual(result.returncode, 0)
        self.assertIn('exactly dark and light', result.stderr)

    def test_repository_palette_sources_have_one_owner_per_data_namespace(self):
        owners = self.assert_palette_ownership()
        self.assertEqual(owners['achroma'], '.chezmoidata/achroma.json')
        self.select_example()
        self.assertEqual(self.assert_palette_ownership(), {**owners, 'example': '.chezmoidata/example.json'})

    def test_repository_selector_resolves_a_valid_palette(self):
        (self.source / '.chezmoidata/theme.yml').write_text(self.configured_selector)
        palettes = json.loads(self.render(HELPER))
        self.assertEqual(set(palettes), {'dark', 'light'})

    def test_partial_overlapping_provider_is_rejected_even_when_merged_palette_renders(self):
        self.select_example()
        (self.source / '.chezmoidata/overlap.yml').write_text('color:\n  example:\n    dark:\n      base: "#123456"\n')
        self.assertIn('dark', json.loads(self.render(HELPER)))
        with self.assertRaisesRegex(AssertionError, 'overlapping palette ownership'):
            self.assert_palette_ownership()

    def test_achroma_palette_and_release_metadata_cannot_be_owned_by_another_file(self):
        for data in ({'color': {'achroma': {'dark': {'base': '#123456'}}}},
                     {'achroma': {'schemaVersion': 1}}):
            with self.subTest(data=data):
                (self.source / '.chezmoidata/other.json').write_text(json.dumps(data))
                with self.assertRaises(AssertionError):
                    self.assert_palette_ownership()


if __name__ == '__main__':
    unittest.main()
