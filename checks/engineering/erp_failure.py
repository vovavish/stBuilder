"""K15 only on the dedicated local MariaDB/ERPNext test site; restores price and service."""
from scenario import *
import subprocess
def wsl(command,code=''):
    return subprocess.run(['wsl.exe','-d','stBuilder-DocDoku-R1','--exec','sh','-c','cd /opt/erp-vkr && '+command],input=code.encode(),check=True,stdout=subprocess.PIPE,timeout=90).stdout.decode()
def price(src,dst):
    wsl('docker compose exec -T backend env/bin/python -',f"""
import frappe,os
frappe.init(site='vkr.local',sites_path=os.getcwd()+'/sites')
frappe.connect()
assert frappe.local.site=='vkr.local'
ref=frappe.db.get_value('Item Price',{{'price_list':'VKR Retail','item_code':'PUMP-100','price_list_rate':{src}}},'name')
assert ref
doc=frappe.get_doc('Item Price',ref)
doc.price_list_rate={dst}
doc.save()
frappe.db.commit()
""")
old=public();files=all_files(old)
item=next(p for p in old if p['code']=='NA-100')
def quote():return api('GET',pub+'/products/'+str(item['productId'])+'/quote',client=guest).json()
assert quote()['price']==85000
price(85000,86000)
try:
    assert quote()['price']==86000 and old==public()
    log('K15-price',initial=85000,updated=86000,revision=item['revisionId'])
finally:
    price(86000,85000)
try:
    wsl('docker compose stop -t 10 backend')
    assert quote()['state']=='UNCONFIRMED' and public()==old and all_files(old)==files
    log('K15-service',available=len(files),state='UNCONFIRMED')
finally:
    wsl('docker compose start backend')
for _ in range(50):
    if quote().get('price')==85000:break
    time.sleep(1)
assert quote()['state']=='CONFIRMED' and quote()['price']==85000
log('K15-recovered',price=85000)
