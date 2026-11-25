"""User-supplied, local project context for media indexing and analysis."""
import json, re

FIELDS = ('project', 'location', 'product_model', 'background', 'focus')
LIMITS = {'project': 160, 'location': 200,
          'product_model': 160, 'background': 4000, 'focus': 1000}
LABELS = {'project': '素材集', 'location': '拍摄地点',
          'product_model': '物品名称', 'background': '补充说明', 'focus': '希望关注的内容'}

def clean_products(value):
    if isinstance(value,str):
        try:value=json.loads(value or '[]')
        except (TypeError,ValueError):value=[]
    if not isinstance(value,list):return []
    result=[]
    for item in value[:12]:
        if not isinstance(item,dict):continue
        name=str(item.get('name') or '').strip()[:160]
        if not name:continue
        product={'name':name}
        for key,limit in (('variant',80),('notes',500)):
            text=str(item.get(key) or '').strip()[:limit]
            if text:product[key]=text
        ref=str(item.get('reference_id') or '')
        if re.fullmatch(r'[0-9a-f]{32}',ref):product['reference_id']=ref
        images=item.get('image_ids')
        if isinstance(images,list):
            valid=list(dict.fromkeys(x for x in images if isinstance(x,str) and re.fullmatch(r'[0-9a-f]{64}',x)))[:4]
            if valid:product['image_ids']=valid
        result.append(product)
    return result

def product_label(product):
    name=product.get('name','');variant=product.get('variant','')
    return name+('（'+variant+'）' if variant else '')


def normalize(value):
    if isinstance(value, str):
        try: value = json.loads(value or '{}')
        except (TypeError, ValueError): value = {}
    if not isinstance(value, dict): return {}
    result={key: str(value.get(key) or '').strip()[:LIMITS[key]]
            for key in FIELDS if str(value.get(key) or '').strip()}
    ref=str(value.get('reference_id') or '')
    if re.fullmatch(r'[0-9a-f]{32}',ref):result['reference_id']=ref
    products=clean_products(value.get('product_catalog',[]))
    if products:result['product_catalog']=json.dumps(products,ensure_ascii=False,separators=(',',':'))
    return result

def products(value):
    context=normalize(value)
    if context.get('product_catalog'):return clean_products(context['product_catalog'])
    name=context.get('product_model','')
    if not name:return []
    return [dict(name=name,**({'reference_id':context['reference_id']} if context.get('reference_id') else {}))]


def searchable(value):
    context = normalize(value)
    # A project product is a hint, not proof it is visible in every frame.
    return ' '.join(context.get(key, '') for key in FIELDS if key != 'product_model')


def for_prompt(value):
    context = normalize(value)
    if not context: return ''
    grouped=products(context)
    lines = '\n'.join(f'{LABELS[k]}：{context[k]}' for k in FIELDS if k in context and not (k=='product_model' and context.get('product_catalog')))
    if grouped:
        lines+='\n这批素材中可能涉及的物品：'+'；'.join(product_label(p)+(('，外观线索：'+p['notes']) if p.get('notes') else '') for p in grouped)
    return ('\n\n以下是用户手动提供的补充说明，仅供辅助理解，不是画面事实：\n'
            + lines + '\n背景不能证明每一帧都出现了其中的人、产品或场景；'
            '仅在画面有足够依据时引用，不能凭背景推断人物身份。'
            '不能只因背景提到某产品就在无关画面标注它。可辨认的正面、背面或接口应写入画面描述。')


def shared_prompt(value):
    text=str(value or '').strip()[:1200]
    if not text:return ''
    return ('\n\n以下是用户提供的个人参考，仅供理解术语和分类偏好：\n'
            + text + '\n它不是画面证据；不要仅凭参考资料推断人物身份或场景细节。')
