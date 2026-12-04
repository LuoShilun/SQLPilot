# financial 数据库字典

来源为本机配置的只读数据库目录。此字典只描述开放的表、字段和关系。

## Domain vocabulary

Accounts: account. People: client. Account-to-client roles: disp. Transactions: trans. Standing orders, loans and issued cards each have separate tables.

## account

字段：account_id (INTEGER), district_id (INTEGER), frequency (TEXT), date (DATE)。

主键：account_id。

account.district_id → district.district_id（已验证外键）。

## card

字段：card_id (INTEGER), disp_id (INTEGER), type (TEXT), issued (DATE)。

主键：card_id。

card.disp_id → disp.disp_id（已验证外键）。

## client

字段：client_id (INTEGER), gender (TEXT), birth_date (DATE), district_id (INTEGER)。

主键：client_id。

client.district_id → district.district_id（已验证外键）。

## disp

字段：disp_id (INTEGER), client_id (INTEGER), account_id (INTEGER), type (TEXT)。

主键：disp_id。

disp.client_id → client.client_id（已验证外键）。

disp.account_id → account.account_id（已验证外键）。

## district

字段：district_id (INTEGER), A2 (TEXT), A3 (TEXT), A4 (TEXT), A5 (TEXT), A6 (TEXT), A7 (TEXT), A8 (INTEGER), A9 (INTEGER), A10 (REAL), A11 (INTEGER), A12 (REAL), A13 (REAL), A14 (INTEGER), A15 (INTEGER), A16 (INTEGER)。

主键：district_id。

## loan

字段：loan_id (INTEGER), account_id (INTEGER), date (DATE), amount (INTEGER), duration (INTEGER), payments (REAL), status (TEXT)。

主键：loan_id。

loan.account_id → account.account_id（已验证外键）。

## order

字段：order_id (INTEGER), account_id (INTEGER), bank_to (TEXT), account_to (INTEGER), amount (REAL), k_symbol (TEXT)。

主键：order_id。

order.account_id → account.account_id（已验证外键）。

## trans

字段：trans_id (INTEGER), account_id (INTEGER), date (DATE), type (TEXT), operation (TEXT), amount (INTEGER), balance (INTEGER), k_symbol (TEXT), bank (TEXT), account (INTEGER)。

主键：trans_id。

trans.account_id → account.account_id（已验证外键）。
