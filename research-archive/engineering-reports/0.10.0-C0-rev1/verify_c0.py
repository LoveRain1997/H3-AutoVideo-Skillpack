#!/usr/bin/env python3
"""C0-READY candidate acceptance checks (no repo mutation)."""
from __future__ import annotations

import json
import re
import sys
from datetime import datetime, timezone
from pathlib import Path

import jsonschema

ROOT = Path(__file__).resolve().parent
REPO = Path(r'D:\Users\Administrator\StudioProjects\H3-AutoVideo-Skillpack')

CHECKS = []
DETAILS = []


def check(check_id: str, condition: bool, detail: str = '') -> None:
    CHECKS.append((check_id, bool(condition), detail))


def load(name: str):
    return json.loads((ROOT / name).read_text(encoding='utf-8'))


def validator_for(name: str):
    schema = load(name)
    jsonschema.Draft202012Validator.check_schema(schema)
    return schema, jsonschema.Draft202012Validator(schema)


def valid(validator, instance) -> bool:
    return not list(validator.iter_errors(instance))


def first_error(validator, instance) -> str:
    errors = sorted(validator.iter_errors(instance), key=lambda e: list(e.path))
    return errors[0].message if errors else ''


schemas = {}
validators = {}
for name in [
    'creative-context-v2.schema.json',
    'music-analysis.schema.json',
    'condition-ast.schema.json',
    'gate-status-v3.schema.json',
    'condition-field-registry.schema.json',
    'route-validators.schema.json',
    'project-binding.schema.json',
]:
    try:
        schema, v = validator_for(name)
        schemas[name] = schema
        validators[name] = v
        check(f'META-{name}', True)
    except Exception as exc:  # pragma: no cover
        schemas[name] = None
        validators[name] = None
        check(f'META-{name}', False, str(exc))

creative = schemas['creative-context-v2.schema.json']
gate = schemas['gate-status-v3.schema.json']
ast_schema = schemas['condition-ast.schema.json']

# ---------------------------------------------------------------- paths
path_pattern = creative['properties']['sources']['items']['$ref']
creative_defs = creative['$defs']
path_schema = creative_defs['sourceDeclaration']['properties']['path']['pattern']

positives = ['refs/a.png', '中文/图.png', 'a/.hidden', 'refs/a b.png', 'refs/a-b_c.png']
negatives = [
    'refs/./a.png', 'refs//a.png', 'refs/a.png/', 'refs/a//b.png', 'refs/../a.png',
    '../a.png', '/abs/a.png', 'refs\\a.png', 'C:secret.png', 'C:/secret.png',
    '\\\\server\\share\\x.png', 'refs/NUL.txt', 'refs/con', 'refs/COM1.log',
    'refs/name.', 'refs/name ', 'refs/<bad>.png', 'refs/a\x00b.txt',
    'refs/a\x1fb.txt', 'refs/a\x7fb.txt', 'refs/a|b.png', 'refs/a?.png',
    'refs/a*.png', 'refs/a"b.png', 'refs/LPT1', 'refs/clock$', 'refs/CONIN$',
]
for s in positives:
    check(f'PATH-ACCEPT-{s}', bool(re.search(path_schema, s)))
for s in negatives:
    check(f'PATH-REJECT-{s!r}', not re.search(path_schema, s))

# creative base fixture
source = {
    'source_id': 'ref_01',
    'kind': 'image',
    'path': 'refs/a.png',
    'content_class': 'binary',
}
base_creative = {
    'schema_version': 'creative-context/v2',
    'task': {
        'route': 'dance',
        'unit': 'whole_music_work',
        'task_type': 'music_only',
        'source_mode': 'create_from_image',
        'delivery_scope': 'design_only',
    },
    'participation': {
        'audio': {'participation': 'reference_only'},
        'lyrics': {'participation': 'not_used'},
    },
    'user_requirements': [],
    'sources': [dict(source)],
    'computed': {
        'resolver_version': 'c0-rev1',
        'contract_resolution': {
            'state': 'RESOLVED',
            'required_sources': [{
                'source_id': 'ref_01',
                'required_by_contract': True,
                'reason_codes': ['ROUTE_BASELINE'],
                'scope_state': 'IN_SCOPE',
                'requirement_state': 'REQUIRED',
                'availability': 'PRESENT',
            }],
            'unresolved_reasons': [],
        },
        'source_integrity': [{
            'source_id': 'ref_01',
            'locked_snapshot': {
                'resolved_path': 'refs/a.png',
                'hash_mode': 'raw_bytes_sha256',
                'byte_length': 10,
                'total_lines': None,
                'source_sha256': 'a' * 64,
            },
            'verification': {
                'integrity_state': 'INTACT',
                'checked_at': '2026-12-11T00:00:00+08:00',
                'observed': {
                    'resolved_path': 'refs/a.png',
                    'byte_length': 10,
                    'total_lines': None,
                    'source_sha256': 'a' * 64,
                },
            },
        }],
        'composition': {
            'composition_origin': 'original',
            'trace_state': 'NOT_REQUIRED',
            'action_count': 0,
            'conflicts': [],
        },
        'lock': {
            'state': 'LOCKED',
            'attempted_at': '2026-12-11T00:00:00+08:00',
            'locked_at': '2026-12-11T00:00:01+08:00',
            'input_fingerprint': 'b' * 64,
            'current_fingerprint': 'b' * 64,
        },
    },
}

cv = validators['creative-context-v2.schema.json']
check('CREATIVE-BASE-VALID', valid(cv, base_creative), first_error(cv, base_creative))

for bad_path in negatives:
    inst = json.loads(json.dumps(base_creative))
    inst['sources'][0]['path'] = bad_path
    check(f'CREATIVE-PATH-REJECT-{bad_path!r}', not valid(cv, inst), bad_path)

# availability no longer carries NOT_APPLICABLE
inst = json.loads(json.dumps(base_creative))
inst['computed']['contract_resolution']['required_sources'][0]['availability'] = 'NOT_APPLICABLE'
check('CREATIVE-AVAILABILITY-REJECTS-NOT-APPLICABLE', not valid(cv, inst))

for state, mutate in [
    ('INCOMPLETE', {'locked_at': None, 'input_fingerprint': None, 'current_fingerprint': None}),
    ('STALE', {'input_fingerprint': 'b' * 64, 'current_fingerprint': None}),
]:
    inst = json.loads(json.dumps(base_creative))
    inst['computed']['lock'] = {
        'state': state,
        'attempted_at': '2026-12-11T00:00:00+08:00',
        'locked_at': '2026-12-11T00:00:01+08:00',
        'input_fingerprint': 'b' * 64,
        'current_fingerprint': 'b' * 64,
    }
    inst['computed']['lock'].update(mutate)
    check(f'CREATIVE-LOCK-{state}-VALID', valid(cv, inst), first_error(cv, inst))

inst = json.loads(json.dumps(base_creative))
inst['computed']['lock']['state'] = 'LOCKED'
inst['computed']['lock']['input_fingerprint'] = None
check('CREATIVE-LOCK-LOCKED-NULL-FP-REJECTED', not valid(cv, inst))

# ---------------------------------------------------------------- gate
gate_base = {
    'schema_version': 'gate-status/v3',
    'generated_at': '2026-12-11T00:00:02+08:00',
    'input': {
        'state': 'FULL',
        'sources': [{
            'source_id': 'ref_01',
            'kind': 'image',
            'path': 'refs/a.png',
            'required_by_contract': True,
            'requirement_reasons': ['ROUTE_BASELINE'],
            'scope_state': 'IN_SCOPE',
            'requirement_state': 'REQUIRED',
            'availability': 'PRESENT',
            'content_class': 'binary',
            'integrity_state': 'INTACT',
            'declared_coverage': None,
            'verified_coverage': 'not_checked',
            'source_sha256': 'a' * 64,
            'byte_length': 10,
            'total_lines': None,
            'reason_codes': [],
            'evidence_ref': None,
        }],
        'degradations': [],
        'reasons': [],
    },
    'contract': {
        'state': 'PASS',
        'stage': 'design',
        'evidence': [{
            'artifact_id': 'creative_context',
            'path': 'task/creative_context.json',
            'artifact_state': 'VALID',
            'artifact_sha256': 'c' * 64,
            'schema_path': 'schemas/creative-context-v2.schema.json',
            'validator_id': 'contract.creative-context.v2',
            'validator_version': '1.0.0',
            'checked_at': '2026-12-11T00:00:01+08:00',
            'stage': 'design',
            'delivery_scope': 'design_only',
            'dependencies': [],
            'input_fingerprint': 'b' * 64,
            'last_valid_snapshot_ref': None,
            'reason_codes': [],
        }],
        'errors': [],
    },
    'review': {'state': 'PENDING', 'basis': {}},
    'execution': {'state': 'NOT_RUN', 'evidence': {}},
}

gv = validators['gate-status-v3.schema.json']
check('GATE-BASE-VALID', valid(gv, gate_base), first_error(gv, gate_base))

inst = json.loads(json.dumps(gate_base))
inst['input']['sources'][0]['requirement_state'] = 'OPTIONAL'
inst['input']['sources'][0]['scope_state'] = 'NOT_IN_SCOPE'
check('GATE-SOURCE-OPTIONAL-NOT-IN-SCOPE-VALID', valid(gv, inst), first_error(gv, inst))

for field, value in [
    ('requirement_state', 'MAYBE'),
    ('scope_state', 'OUT'),
    ('availability', 'NOT_APPLICABLE'),
    ('integrity_state', 'BROKEN'),
    ('verified_coverage', 'partial_but_ok'),
]:
    inst = json.loads(json.dumps(gate_base))
    inst['input']['sources'][0][field] = value
    check(f'GATE-REJECT-{field}-{value}', not valid(gv, inst))

for state in ['PENDING', 'REVIEWED', 'USER_SKIPPED']:
    inst = json.loads(json.dumps(gate_base))
    inst['review']['state'] = state
    if state == 'REVIEWED':
        inst['review']['basis'] = {
            'receipt_path': 'task/reviews/rcpt.json',
            'receipt_sha256': 'd' * 64,
            'review_request_sha256': 'e' * 64,
            'reviewer': 'independent',
            'reviewed_at': '2026-12-11T00:00:00+08:00',
            'reviewed_artifacts': [{'artifact_id': 'creative_context', 'artifact_sha256': 'c' * 64}],
        }
    elif state == 'USER_SKIPPED':
        inst['review']['basis'] = {
            'skip_receipt_path': 'task/reviews/skip.json',
            'skip_receipt_sha256': 'f' * 64,
            'user_confirmation_id': 'u-1',
            'confirmed_at': '2026-12-11T00:00:00+08:00',
        }
    check(f'GATE-REVIEW-{state}-VALID', valid(gv, inst), first_error(gv, inst))

inst = json.loads(json.dumps(gate_base))
inst['review']['state'] = 'REVIEWED'
check('GATE-REVIEWED-WITHOUT-BASIS-REJECTED', not valid(gv, inst))

inst = json.loads(json.dumps(gate_base))
inst['input']['sources'][0]['path'] = 'refs/../a.png'
check('GATE-SOURCE-PATH-TRAVERSAL-REJECTED', not valid(gv, inst))
inst = json.loads(json.dumps(gate_base))
inst['contract']['evidence'][0]['path'] = 'C:/secret.json'
check('GATE-CONTRACT-PATH-DRIVE-REJECTED', not valid(gv, inst))

for state, evidence in [
    ('READY', {'capability_snapshot_sha256': '1' * 64, 'engine': 'tela', 'model': 'seedance', 'mode': 'fl2va', 'verified_at': '2026-12-11T00:00:00+08:00'}),
    ('GENERATED', {'run_id': 'r1', 'runner': 'tela', 'outputs': [{'path': 'segments/S01.mp4', 'sha256': '2' * 64}], 'started_at': '2026-12-11T00:00:00+08:00', 'finished_at': '2026-12-11T00:01:00+08:00'}),
    ('FAILED', {'run_id': 'r1', 'runner': 'tela', 'error': 'boom', 'failed_at': '2026-12-11T00:01:00+08:00'}),
]:
    inst = json.loads(json.dumps(gate_base))
    inst['execution'] = {'state': state, 'evidence': evidence}
    check(f'GATE-EXECUTION-{state}-VALID', valid(gv, inst), first_error(gv, inst))

# ---------------------------------------------------------------- AST + migration
av = validators['condition-ast.schema.json']
migration = load('condition-migration.json')
registry = load('condition-field-registry.json')
rv = validators['route-validators.schema.json']
route_registry = load('route-validators.json')
matrix = load('route-units-v5-task-type-matrix.json')

check('MIGRATION-COUNT-17', migration['counts']['artifact_condition_occurrences'] == 17, str(migration['counts']))
check('MIGRATION-UNIQUE-11', migration['counts']['unique_artifact_conditions'] == 11, str(migration['counts']))
check('MIGRATION-MATERIAL-3', migration['counts']['material_condition_occurrences'] == 3, str(migration['counts']))

v4 = json.loads((REPO / 'core' / 'quality' / 'route-units.json').read_text(encoding='utf-8'))
three_free = []
for route_name, route in v4['routes'].items():
    for artifact_id, entry in (route.get('artifact_contract') or {}).items():
        if not any(k in entry for k in ('required_scopes', 'required_when', 'not_applicable_when')):
            three_free.append(f'{route_name}/{artifact_id}')
check('V4-NO-THREE-FREE-ARTIFACTS', not three_free, ','.join(three_free))
check('FIELD-REGISTRY-VALID', valid(validators['condition-field-registry.schema.json'], registry))
check('ROUTE-VALIDATORS-REGISTRY-VALID', valid(rv, route_registry), first_error(rv, route_registry))
check('ROUTE-VALIDATORS-STAGE-MODEL', route_registry['stage_model'] == {'design': 'design_only', 'prompts': 'prompts', 'build': 'build', 'preflight': 'build', 'generate': 'generate'})

all_ast_nodes = []
for occ in migration['occurrences']:
    check(f"AST-{occ['legacy_id']}", valid(av, occ['target_ast']), first_error(av, occ['target_ast']))
    for f in occ['field_refs']:
        check(f"FIELD-REF-{occ['legacy_id']}-{f}", f in registry['fields'])
    all_ast_nodes.append(occ['target_ast'])
for mc in migration['material_conditions']:
    check(f"AST-{mc['legacy_id']}", valid(av, mc['target_ast']), first_error(av, mc['target_ast']))
    for f in mc['field_refs']:
        check(f"FIELD-REF-{mc['legacy_id']}-{f}", f in registry['fields'])

for fid, fdef in registry['fields'].items():
    for op in fdef['allowed_ops']:
        check(f"FIELD-OP-{fid}-{op}", op in ('eq', 'in'))

# matrix condition integrity
def walk(node, path='$'):
    if isinstance(node, dict):
        if node.get('op') == 'in':
            check(f"MATRIX-IN-ARRAY-{path}", isinstance(node.get('value'), list) and len(node['value']) > 0, path)
            if isinstance(node.get('value'), list):
                check(f"AST-MATRIX-IN-{path}", valid(av, node), first_error(av, node))
        if 'field' in node and 'op' in node:
            check(f"AST-MATRIX-LEAF-{path}", valid(av, node), first_error(av, node))
        for k, v in node.items():
            walk(v, f'{path}/{k}')
    elif isinstance(node, list):
        for i, v in enumerate(node):
            walk(v, f'{path}/{i}')

walk(matrix)
check('MATRIX-PATH-PATTERN-SYNC', matrix['path_policy']['schema_pattern'] == path_schema)
check('MATRIX-NO-EMPTY-ALL-ANY', not any(
    isinstance(n, dict) and any(k in n and n[k] in ('', [], None) for k in ('all', 'any'))
    for n in [matrix]
))  # shallow; deep walk above already checks AST leaves; explicit deep check below

def find_empty(node, path='$'):
    found = []
    if isinstance(node, dict):
        for k in ('all', 'any'):
            if k in node and node[k] in ('', [], None):
                found.append(f'{path}/{k}')
        for k, v in node.items():
            found.extend(find_empty(v, f'{path}/{k}'))
    elif isinstance(node, list):
        for i, v in enumerate(node):
            found.extend(find_empty(v, f'{path}/{i}'))
    return found

empty = find_empty(matrix)
check('MATRIX-NO-EMPTY-ALL-ANY-DEEP', not empty, ','.join(empty))

# task types and units coverage
matrix_task_types = set()
matrix_units = set()
for route in matrix['routes'].values():
    matrix_units.add(route['unit'])
    for tt, spec in (route.get('task_types') or {}).items():
        matrix_task_types.add(tt)
        if spec.get('unit_override'):
            matrix_units.add(spec['unit_override'])
check('FIELD-TASK-TYPES-COVER-MATRIX', matrix_task_types.issubset(set(registry['fields']['task.task_type']['enum'])), str(matrix_task_types))
check('FIELD-UNITS-COVER-MATRIX', matrix_units.issubset(set(registry['fields']['task.unit']['enum'])), str(matrix_units))

# route validators
ids = [v['validator_id'] for v in route_registry['validators']]
check('ROUTE-VALIDATORS-UNIQUE-IDS', len(ids) == len(set(ids)))
gate_stage_enum = set(gate['properties']['contract']['properties']['stage']['enum'])
gate_scope_enum = set(gate['$defs']['contractEvidence']['properties']['delivery_scope']['enum'])
for v in route_registry['validators']:
    check(f"ROUTE-VALIDATOR-STAGES-{v['validator_id']}", set(v['stages']).issubset(gate_stage_enum))
    check(f"ROUTE-VALIDATOR-SCOPES-{v['validator_id']}", set(v['delivery_scopes']).issubset(gate_scope_enum))
    for origin in v['legacy_origins']:
        check(f"ROUTE-VALIDATOR-ORIGIN-{v['validator_id']}-{origin['file']}", (REPO / origin['file']).exists())

# ---------------------------------------------------------------- misc C0 contracts
exit_codes = load('exit-codes.json')
check('EXIT-CODES-FROZEN', exit_codes['codes'] == {'0': 'PASS', '1': 'BLOCKED', '2': 'USAGE', '3': 'NOT_RUN'})
check('EXIT-CODES-STALE-BLOCKED', exit_codes['context_lock']['STALE'] == 1)
check('EXIT-CODES-INCOMPLETE-BLOCKED', exit_codes['context_lock']['INCOMPLETE'] == 1)

c0v = load('0.10.0-C0-test-vectors.json')
for vec in c0v['path_security_vectors']:
    matched = bool(re.search(path_schema, vec['path']))
    check(f"C0-VECTOR-PATH-{vec['path']!r}", (vec['expected'] == 'ACCEPT') == matched, vec['expected'])

for vec in c0v['lock_state_vectors']:
    inst = json.loads(json.dumps(base_creative))
    lock = {k: vec[k] for k in ('state', 'attempted_at', 'locked_at', 'input_fingerprint', 'current_fingerprint')}
    inst['computed']['lock'] = lock
    check(f"C0-VECTOR-LOCK-{vec['state']}-{vec['expected']}", (vec['expected'] == 'VALID') == valid(cv, inst))

for vec in c0v['availability_vectors']:
    inst = json.loads(json.dumps(base_creative))
    inst['computed']['contract_resolution']['required_sources'][0]['availability'] = vec['availability']
    check(f"C0-VECTOR-AVAIL-{vec['availability']}", (vec['expected'] == 'ACCEPT') == valid(cv, inst))

for vec in c0v['gate_source_vectors']:
    inst = json.loads(json.dumps(gate_base))
    for k in ('scope_state', 'requirement_state', 'availability'):
        inst['input']['sources'][0][k] = vec[k]
    check(f"C0-VECTOR-GATE-{vec['scope_state']}-{vec['requirement_state']}-{vec['availability']}", (vec['expected'] == 'ACCEPT') == valid(gv, inst))

check('C0-VECTOR-COUNTS', c0v['condition_migration_vectors']['artifact_condition_occurrences'] == 17 and c0v['condition_migration_vectors']['unique_artifact_conditions'] == 11 and c0v['condition_migration_vectors']['material_condition_occurrences'] == 3)
registered_ids = set(ids)
for vec in c0v['route_validator_vectors']:
    check(f"C0-VECTOR-VALIDATOR-{vec['validator_id']}", vec['validator_id'] in registered_ids)

# ---------------------------------------------------------------- report
passed = sum(1 for _, ok, _ in CHECKS if ok)
failed = [c for c in CHECKS if not c[1]]
result = {
    'total': len(CHECKS),
    'passed': passed,
    'failed': len(failed),
    'failed_checks': [{'id': cid, 'detail': detail} for cid, _, detail in failed],
    'checks': [{'id': cid, 'ok': ok, 'detail': detail} for cid, ok, detail in CHECKS],
}
(ROOT / 'C0-验收结果.json').write_text(json.dumps(result, ensure_ascii=False, indent=2) + '\n', encoding='utf-8')
print(f'{passed}/{len(CHECKS)} checks passed')
for cid, _, detail in failed:
    print('FAIL', cid, detail)
sys.exit(0 if not failed else 1)
