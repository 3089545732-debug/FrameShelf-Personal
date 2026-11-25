import json,sys
from .resolve_adapter import range_operation
print('FRAMESHELF_RANGE:'+json.dumps(range_operation(**json.load(sys.stdin))))
