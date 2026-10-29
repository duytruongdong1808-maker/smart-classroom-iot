# ThingsBoard CE (N07)

Single-node ThingsBoard CE and PostgreSQL for local development. This follows the [official Windows Docker layout](https://thingsboard.io/docs/installation/docker-windows/) with `SERVER_PORT=9090` and host MQTT port 1884. Docker is not installed here; the compose file, login, device flow and gateway connection have not been run or verified on hardware.

## Run and stop

1. Install Docker Desktop and allow at least 4 GB RAM. From the repository root, copy `.env.example` to `.env`; set `TB_POSTGRES_DB`, `TB_POSTGRES_USER`, and a unique `TB_POSTGRES_PASSWORD`. Do not commit `.env`.
2. From `thingsboard/`, initialize a new database once, with demo users:

   ```powershell
   docker compose --env-file ../.env run --rm -e INSTALL_TB=true -e LOAD_DEMO=true thingsboard-ce
   docker compose --env-file ../.env up -d
   docker compose --env-file ../.env logs -f thingsboard-ce
   ```

3. Open http://localhost:8080. With demo data, the official demo tenant login is `tenant@thingsboard.org` / `tenant`. Change the password. A clean install has no demo tenant; create one through the system administrator. See the official installation guide above.
4. Stop with `docker compose --env-file ../.env down`; the named database volume remains. Restart with `docker compose --env-file ../.env up -d`.

## Device and gateway

In the tenant UI create a device, open its credentials and copy its access token. Set the gateway environment `TB_LOCAL_HOST=localhost`, `TB_LOCAL_PORT=1884`, and `TB_LOCAL_TOKEN=<device token>` privately, then start the gateway. The MQTT device API uses the token as username; verify the gateway actually supports these optional variables before relying on local mirroring. The locked MQTT contract specifies `COREIOT_HOST`, `COREIOT_MQTT_PORT`, and `COREIOT_DEVICE_TOKEN` for the CoreIOT connection, and does not define local mirror variables. The gateway implementation is owned separately.

Test after installation by publishing telemetry via the gateway and checking latest telemetry on the device; then check an allowed RPC and its final ACK. No container or hardware test has been performed on this machine.
