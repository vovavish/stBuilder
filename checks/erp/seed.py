"""Run inside the private ERPNext container, once the local site exists."""
import frappe, os, json, secrets
from pathlib import Path
from datetime import date
frappe.init(site="vkr.local",sites_path=str(Path.cwd()/"sites"))
frappe.connect()
assert frappe.local.site == 'vkr.local'
frappe.set_user("Administrator")
frappe.flags.in_install=False
company="VKR Pumps"
from erpnext.setup.setup_wizard.setup_wizard import setup_complete
from frappe.custom.doctype.custom_field.custom_field import create_custom_fields
year=date.today().year
if not frappe.db.exists('Company',company):
    setup_complete(frappe._dict(company_name=company,company_abbr="VKR",abbr='VKR',country=frappe.db.get_value("Country",{"code":"ru"},"name"),currency="RUB",language="en",
        timezone="Europe/Moscow",fy_start_date=f"{year}-01-01",fy_end_date=f"{year}-12-31",
        chart_of_accounts="Standard",domain="Manufacturing",setup_demo=0,company_tagline="VKR"))
    frappe.db.commit()
def insert(kind,**kw):return frappe.get_doc(dict(doctype=kind,**kw)).insert()
def one(kind,filters):
    found=frappe.db.get_value(kind,filters,"name")
    if not found:raise ValueError((kind,list(filters.keys())))
    return found
def ensure(kind,filters,**kw):
    return frappe.db.get_value(kind,filters,"name") or insert(kind,**filters,**kw).name
warehouse=one('Warehouse',dict(company=company,is_group=0,warehouse_name="Stores"))
group=one('Customer Group',dict(is_group=0))
territory=one('Territory',dict(is_group=0))
customer=ensure('Customer',{'customer_name':'VKR test customer'},customer_type='Company',customer_group=group,territory=territory)
price_list=ensure('Price List',{'price_list_name':'VKR Retail'},currency='RUB',enabled=1,selling=1)
create_custom_fields({'Sales Order':[dict(fieldname='custom_site_request',label='Site request',fieldtype='Data',unique=1,insert_after='customer'),
    dict(fieldname='custom_request_contact',label='Contact',fieldtype='Data',insert_after='custom_site_request')]})
frappe.db.commit()
for i,(code,qty,rate) in enumerate([('PUMP-100',7,85000),('PUMP-160',4,124000),('PUMP-250',2,168000)]):
    ensure('Item',dict(item_code=code),item_name=code,stock_uom='Nos',item_group='Products',is_stock_item=1)
    ensure('Item Price',dict(item_code=code,price_list=price_list),price_list_rate=rate,currency='RUB',selling=1,uom='Nos')
    if not frappe.db.exists('Bin',dict(item_code=code,warehouse=warehouse)):
        receipt=insert('Stock Entry',stock_entry_type='Material Receipt',purpose='Material Receipt',company=company,to_warehouse=warehouse,
            items=[dict(item_code=code,t_warehouse=warehouse,qty=qty,basic_rate=rate//2,uom='Nos',stock_uom='Nos',conversion_factor=1)])
        receipt.submit()
    frappe.db.commit()
role='VKR Catalog API'
if not frappe.db.exists('Role',role): insert('Role',role_name=role,desk_access=1)
from frappe.permissions import add_permission,update_permission_property
for kind in ['Item','Item Price','Bin','Sales Order','Customer','Price List','Warehouse','Company']:
    if not frappe.db.exists('Custom DocPerm',dict(parent=kind,role=role)):
        add_permission(kind,role,0)
    for prop in ['read','create','write','submit','cancel','delete']:
        enabled=prop=='read' or (kind=='Sales Order' and prop=='create')
        update_permission_property(kind,role,0,prop,int(enabled))
user='catalog-vkr@example.org'
if not frappe.db.exists('User',user):
    insert('User',email=user,first_name='VKR Catalog',enabled=1,send_welcome_email=0,user_type='System User',roles=[dict(role=role)])
u=frappe.get_doc('User',user)
if not u.api_key:
    u.api_key=frappe.generate_hash(length=15)
    u.api_secret=frappe.generate_hash(length=32)
    u.save()
frappe.db.commit()
secret=u.get_password('api_secret')
path=Path('/tmp/vkr-erp-service.json')
os.umask(0o077)
path.write_text(json.dumps(dict(token=u.api_key+':'+secret,company=company,warehouse=warehouse,priceList=price_list,customer=customer)))
print('ERP READY',warehouse,price_list,frappe.has_permission('Sales Order','create',user=user),frappe.has_permission('Sales Order','submit',user=user))
frappe.destroy()
