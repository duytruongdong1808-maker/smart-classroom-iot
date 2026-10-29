from .config import setting
from .mqtt_bridge import Bridge

def local_bridge(db, loop):
    return Bridge(db, loop, setting('TB_LOCAL_HOST'), setting('TB_LOCAL_PORT', '1884'), setting('TB_LOCAL_TOKEN'))
