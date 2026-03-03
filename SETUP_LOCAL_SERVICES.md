# Layflow Local Services Setup Guide

> **See also**: [docs/INFRASTRUCTURE.md](docs/INFRASTRUCTURE.md) for full-stack operational reference (Milvus collections, LiteLLM models, query pipeline).

This guide explains how to set up Layflow to work with local services instead of Docker containers.

## Required Services

Layflow requires the following services to be running locally:
- MongoDB (port 27017)
- Redis (port 6383, no password)
- Milvus (port 19530)

## Service Setup

### 1. MongoDB
Already running via systemd:
```bash
systemctl status mongod
```

### 2. Redis
Already running on port 6383 (started by existing services):
```bash
# Verify with:
redis-cli -p 6383 ping
# Should return PONG
```

### 3. Milvus
Already running as a standalone service:
```bash
# Verify with:
python -c "from pymilvus import connections; connections.connect('default', host='127.0.0.1', port='19530'); print('Connected')"
```

## Environment Configuration

The `.env` file in Layflow has been updated to point to localhost services:
```bash
MONGODB_URL=127.0.0.1:27017
REDIS_DSN=redis://127.0.0.1:6383/0
REDIS_PASSWORD=
MILVUS_URI=http://127.0.0.1:19530
```

## Testing Connectivity

You can verify all services are working with:

```bash
# MongoDB
python -c "from pymongo import MongoClient; client = MongoClient('mongodb://127.0.0.1:27017'); print('MongoDB connected:', client.server_info()['version'])"

# Redis
python -c "import redis; r = redis.Redis(host='127.0.0.1', port=6383, decode_responses=True); print('Redis connected:', r.ping())"

# Milvus
python -c "from pymilvus import connections, utility; connections.connect('default', host='127.0.0.1', port='19530'); print('Milvus connected successfully')"
```

## Workflow Testing

You can test workflow functionality with:
```bash
cd backend
PYTHONPATH=. python -c "from app.engine.workflow_engine import WorkflowEngine; print('Workflow engine ready')"
```

This setup avoids Docker complexity while maintaining full functionality.