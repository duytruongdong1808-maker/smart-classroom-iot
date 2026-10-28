# Intelligent Classroom Monitoring and Energy Management System (ESP32-S3, Edge AI, CoreIOT)

An HCMUT IoT course project for a two-student team.

## Architecture

UNO #1 collects sensor data and runs TinyML, then sends data via ESP-NOW to UNO #2. UNO #2 controls classroom devices and hosts a web server and OTA updates. It communicates over HTTP with a PC Gateway (FastAPI), which publishes to CoreIOT over MQTT and also feeds the Streamlit dashboard and local ThingsBoard.

## Folders and owners

| Folder | Purpose | Owner |
| --- | --- | --- |
| `firmware/` | UNO firmware and shared components | Member 1 |
| `ai/` | TinyML and anomaly detection | Member 1 (TinyML); assignment pending (anomaly detection) |
| `gateway/` | PC gateway, API, UI, and storage | Member 2 |
| `dashboard/` | Event detection and Streamlit dashboard | Member 1 (event detector); Member 2 (Streamlit) |
| `coreiot/` | CoreIOT dashboards and rule chains | Member 2 |
| `thingsboard/` | Local ThingsBoard integration | Member 2 |
| `tests/` | Project tests | Both members |
| `docs/` | Project documentation and contracts | Both members |
| `evidence/` | Screenshots, logs, and video links | Both members |
| `.github/` | Repository configuration | Both members |

## Quick start

Placeholder: setup and run instructions will be added when implementation begins.

## Team

| Member | Name / GitHub |
| --- | --- |
| Member 1 | TBD |
| Member 2 | TBD |
