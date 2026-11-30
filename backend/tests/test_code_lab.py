import pytest
from fastapi import HTTPException
from chaos.code_lab import Source, analyze, preset

def test_preset_finds_real_exception_evidence():
    result = analyze(Source(**preset()))
    assert result['runnable']
    assert len(result['findings']) == 2
    assert all(f['line'] > 0 and 'raise' in f['evidence'] for f in result['findings'])

def test_analysis_does_not_execute_source():
    assert not analyze(Source(source="raise RuntimeError('must not execute')"))['runnable']

def test_invalid_source_returns_location():
    with pytest.raises(HTTPException) as e:
        analyze(Source(source='def broken('))
    assert e.value.status_code == 422

@pytest.mark.asyncio
@pytest.mark.parametrize('service', ['AWS:cloudfront','AWS:apigateway','AWS:rds','AWS:s3','Azure:apim','GCP:gateway',None])
async def test_non_runtime_rejected_before_execution(service):
    from chaos.code_lab import run
    with pytest.raises(HTTPException) as e:
        await run(Source(source='def handle(event): return 1',service=service))
    assert e.value.status_code == 422

def test_project_roles_have_real_files():
    from chaos.code_lab import project
    from chaos.capabilities import application_allowed
    p = project()
    assert 'CREATE TABLE products' in p['files']['db/001_schema.sql']
    for service in p['manifest']['services']:
        for file in service['files']:
            assert file in p['files']
            if file.endswith('.py'): assert application_allowed(service['service'])
    assert 'frontend/index.html' in p['files']
