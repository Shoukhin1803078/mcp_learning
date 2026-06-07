#!/bin/bash

# Ensure logs directory exists
mkdir -p logs

# Run docker compose and log all output to file AND show in console
docker compose up --build 2>&1 | tee logs/docker-compose.log
