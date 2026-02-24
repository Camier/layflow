# README - Extraction du moteur Workflow Layra

Ce guide fournit une version "copier-coller" pour extraire et reutiliser uniquement le moteur workflow de Layra/Layflow, sans embarquer tout le projet.

## 1) Scope minimal a copier

Copiez ces modules dans votre nouveau projet:

```text
backend/app/workflow/
backend/app/models/workflow.py
backend/app/db/redis.py
backend/app/utils/timezone.py
backend/app/core/logging.py
```

Fichiers coeur du moteur dans `backend/app/workflow/`:

- `workflow_engine.py`: orchestration des noeuds, controle d execution, checkpoints, appels LLM.
- `graph.py`: construction/validation du DAG.
- `sandbox.py`: execution des noeuds code en sandbox Docker (ou host mode).
- `code_scanner.py`: filtrage des patterns de code dangereux.
- `llm_service.py`, `mcp_tools.py`, `utils.py`: integration LLM, MCP et utilitaires.

## 2) Dependances runtime

Minimum recommande:

- Python 3.10+
- `pydantic`
- `redis` (client async: `redis.asyncio`)
- `docker` (si sandbox Docker)

Optionnel selon votre integration:

- `fastapi`, `uvicorn` (si vous exposez une API)
- Kafka/queue manager (si vous reprenez le mode "task queue" comme l endpoint `/execute`)

## 3) Adapter les imports

Dans le code d origine, les imports sont sous le namespace `app.*`.
Dans votre projet, remplacez-les par vos chemins locaux.

Exemple:

```python
# avant
from app.db.redis import redis
from app.core.logging import logger

# apres
from your_project.redis_client import redis
from your_project.logging import logger
```

## 4) Sandbox code: Docker ou host

Par defaut, le moteur utilise `python-sandbox:latest`.

### Option A - Docker (recommande)

1. Construire une image Python sandboxee (base `python:3.10-slim` + user non-root).
2. La taguer en `python-sandbox:latest`.
3. Verifier que le chemin partage existe (`settings.sandbox_shared_volume`).

### Option B - Host mode (debug seulement)

Le moteur peut executer du code directement sur la machine hote, sans Docker.

Variables d environnement necessaires:

```bash
export LAYRA_CODE_SANDBOX=host
export ALLOW_HOST_SANDBOX=1
```

Attention: ce mode n est pas une barriere de securite. A utiliser uniquement en environnement de confiance.

## 5) Redis: requis en pratique sur la version actuelle

Dans la version locale actuelle de `WorkflowEngine`, `start()` passe par `check_cancellation()`, qui lit Redis.
Donc, sans adaptation du code, Redis reste necessaire meme pour une execution "directe".

Si vous voulez un mode sans Redis, il faut au minimum:

- court-circuiter `check_cancellation()` quand `task_id` est vide,
- desactiver/adapter les ecritures d etat (`_update_node_status`, events, checkpoints),
- ou fournir un backend de stockage compatible.

## 6) Execution directe minimale

Exemple "copier-coller" (sans API):

```python
import asyncio
from app.workflow.workflow_engine import WorkflowEngine


nodes = [
    {"id": "node_start", "type": "start", "data": {"name": "Start"}},
    {
        "id": "node_code",
        "type": "code",
        "data": {
            "name": "Hello",
            "code": "print('Hello world')",
            "pip": {},
            "imageUrl": "",
        },
    },
]

edges = [{"source": "node_start", "target": "node_code"}]
global_variables = {}


async def run_workflow() -> None:
    async with WorkflowEngine(
        username="testuser",
        nodes=nodes,
        edges=edges,
        global_variables=global_variables,
        start_node="node_start",
    ) as engine:
        ok, _, msg = engine.get_graph()
        if not ok:
            raise ValueError(msg)

        await engine.start()
        print(engine.context)


if __name__ == "__main__":
    asyncio.run(run_workflow())
```

## 7) Reprendre l API d origine (optionnel)

Endpoint principal: `backend/app/api/endpoints/workflow.py` -> `POST /execute`

Flux general:

1. Validation du workflow
2. Initialisation etat Redis (`workflow:{task_id}`, `workflow:events:{task_id}`)
3. Envoi de la tache en queue (`task_queue_manager.send_workflow_task`)
4. Retour `task_id`

Pour une integration simple, vous pouvez ignorer la queue et appeler `WorkflowEngine` directement.

## 8) Checklist de securite

- Garder `code_scanner.py` actif avant toute execution de code.
- Garder la sandbox Docker avec user non-root et limites CPU/RAM.
- Ne jamais committer de secrets dans les workflows JSON (`api_key`, `apiKey`, etc.).
- Eviter Host mode en production.

## 9) Verification rapide

Depuis la racine du workspace:

```bash
python3 backend/scripts/run_workflow_headless.py \
  --workflow backend/app/engine/templates/workflow_v5_CONFIGURED_FIXED_SANITIZED.json \
  --validate-only
```

Si vous exposez l API:

```bash
cd backend
PYTHONPATH=. uvicorn app.main:app --host 127.0.0.1 --port 8090
```

---

En bref: le moteur workflow est bien encapsule dans `backend/app/workflow/`, mais sur la version actuelle il est fortement couple a Redis (etat/cancel/checkpoint). Pour une extraction "ultra-legere", prevoyez soit un backend Redis minimal, soit un petit patch de desactivation de ces chemins.
