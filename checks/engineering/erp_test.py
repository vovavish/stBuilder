from scenario import *
config=json.loads((work/'erp.json').read_text())
secret=config['token']
headers={'X-Frappe-Site-Name':'vkr.local','Authorization':'token '+secret}
def frappe(resource,fields,filters):
    r=guest.get('http://127.0.0.1:18002/api/resource/'+resource,headers=headers,params={'fields':json.dumps(fields),'filters':json.dumps(filters)},timeout=12)
    if not r.ok:print(resource, r.status_code,r.text[:240])
    r.raise_for_status()
    return r.json()['data']
def query():
    print(frappe('Item Price',['price_list_rate','currency','uom','valid_from','valid_upto'],dict(item_code='PUMP-100',price_list=config['priceList'],selling=1)))
    print(frappe('Bin',['actual_qty'],dict(item_code='PUMP-100',warehouse=config['warehouse'])))
    print('orders',len(frappe('Sales Order',['name','docstatus'],{})))
def order():
    old=public()
    call('/erp',dict(config,code='PUMP-100'))
    for item in old:
        code='PUMP-'+item['code'][-3:]
        pid=item['productId']
        call('/products/'+str(pid)+'/erp',dict(code=code))
        quote=api('GET',pub+'/products/'+str(pid)+'/quote',client=guest).json()
        assert quote['state']=='CONFIRMED'
        assert (quote['price'],quote['quantity'])=={'PUMP-100':(85000,7),'PUMP-160':(124000,4),'PUMP-250':(168000,2)}[code]
        log('ERP',product=item['code'],code=code,**quote)
    rec=next(p for p in old if p['code']=='NA-100')
    key=work/'request-id'
    if not key.exists():key.write_text(str(uuid.uuid4()))
    url=pub+'/products/'+str(rec['productId'])+'/requests'
    b=dict(key=key.read_text(),contact='test@example.org',qty=2,price=85000)
    a=api('POST',url,client=guest,json=b).json()
    again=api('POST',url,client=guest,json=b).json()
    assert a==again
    rows=frappe('Sales Order',['name','custom_site_request','docstatus','total_qty','grand_total'],{'name':a['order']})
    assert len(rows)==1 and rows[0]['docstatus']==0 and rows[0]['total_qty']==2 and rows[0]['grand_total']==170000,rows
    assert len(frappe('Sales Order',['name'],{'custom_site_request':rows[0]['custom_site_request']}))==1
    api('POST',url,client=guest,json=dict(b,qty=1),expected=(422,))
    assert old==public()
    log('K13',order=a['order'],docstatus=0,quantity=2,total=170000,requests=2,documents=1)
if __name__=='__main__':
    query()
    order()
