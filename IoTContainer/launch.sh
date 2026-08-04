#!/usr/bin/env bash
set -euo pipefail

for i in {1..5}; do
  docker compose -p "contenedor_$i" down -v --remove-orphans || true
done

docker compose build

for i in {1..5}; do
  docker compose -p "contenedor_$i" up -d
done
