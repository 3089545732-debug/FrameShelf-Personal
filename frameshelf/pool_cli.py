import json,sys
from .pool_bridge import operate
print(json.dumps(operate(**json.load(sys.stdin))))
