import json, os, sys
sys.path.insert(0, 'backend')
# legacy path insertion retained for compatibility – no change needed
from app.scripts.run_workflow_headless import _load_workflow_json, _wire_litellm

os.environ['LAYFLOW_WIRE_LITELLM'] = '1'
os.environ['LITELLM_PROXY_URL'] = 'http://127.0.0.1:4000/v1'
os.environ['LITELLM_MASTER_KEY'] = 'sk-HTl2EYE9neqdZcsjm2zt_Q'

workflow = _load_workflow_json('backend/app/workflows/templates/workflow_v5_CONFIGURED_FIXED_SANITIZED.json')
print("Before wiring:")
for node in workflow['nodes']:
    if node.get('type') == 'vlm':
        cfg = node.get('data', {}).get('modelConfig', {})
        if cfg:
            print(f"  {node['id']}: model_url={cfg.get('model_url')}, api_key={cfg.get('api_key', 'none')[:10] if cfg.get('api_key') else 'none'}")

_wire_litellm(workflow)
print("\nAfter wiring:")
for node in workflow['nodes']:
    if node.get('type') == 'vlm':
        cfg = node.get('data', {}).get('modelConfig', {})
        if cfg:
            print(f"  {node['id']}: model_url={cfg.get('model_url')}, api_key={cfg.get('api_key', 'none')[:10] if cfg.get('api_key') else 'none'}")
            if cfg.get('model_url') == 'https://api.deepseek.com/v1':
                print(f"    WARNING: still original URL!")
