import json
from .resolve_adapter import inventory
if __name__=='__main__': print('FRAMESHELF_SNAPSHOT:'+json.dumps(inventory(),ensure_ascii=True))
