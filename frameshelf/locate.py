import json,sys
from .resolve_adapter import locate_entry
print(json.dumps(locate_entry(**json.load(sys.stdin))))
