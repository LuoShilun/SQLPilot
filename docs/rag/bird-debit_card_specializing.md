# debit_card_specializing 数据库字典

来源为本机配置的只读数据库目录。此字典只描述开放的表、字段和关系。

## Domain vocabulary

Card purchase records: transactions_1k. Merchant stations: gasstations. Product categories: products. Customer records: customers. Month-level records: yearmonth.

## customers

字段：CustomerID (INTEGER), Segment (TEXT), Currency (TEXT)。

主键：CustomerID。

## gasstations

字段：GasStationID (INTEGER), ChainID (INTEGER), Country (TEXT), Segment (TEXT)。

主键：GasStationID。

## products

字段：ProductID (INTEGER), Description (TEXT)。

主键：ProductID。

## transactions_1k

字段：TransactionID (INTEGER), Date (DATE), Time (TEXT), CustomerID (INTEGER), CardID (INTEGER), GasStationID (INTEGER), ProductID (INTEGER), Amount (INTEGER), Price (REAL)。

主键：TransactionID。

## yearmonth

字段：CustomerID (INTEGER), Date (TEXT), Consumption (REAL)。

主键：Date, CustomerID。
