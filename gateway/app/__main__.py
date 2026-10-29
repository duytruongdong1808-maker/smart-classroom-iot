"""Run the gateway using its configured host and port."""

import uvicorn
from .config import setting

uvicorn.run(
    'gateway.app.main:app', host=setting(
        'GATEWAY_HOST', '0.0.0.0'), port=int(
            setting(
                'GATEWAY_PORT', '8000')))
