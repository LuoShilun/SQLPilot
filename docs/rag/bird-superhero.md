# superhero 数据库字典

来源为本机配置的只读数据库目录。此字典只描述开放的表、字段和关系。

## Domain vocabulary

Hero identity and categories: superhero. Many-to-many powers: hero_power and superpower. Attribute scores: hero_attribute and attribute. Names for publishers, races and alignments use separate lookup tables.

## alignment

字段：id (INTEGER), alignment (TEXT)。

主键：id。

## attribute

字段：id (INTEGER), attribute_name (TEXT)。

主键：id。

## colour

字段：id (INTEGER), colour (TEXT)。

主键：id。

## gender

字段：id (INTEGER), gender (TEXT)。

主键：id。

## hero_attribute

字段：hero_id (INTEGER), attribute_id (INTEGER), attribute_value (INTEGER)。

hero_attribute.hero_id → superhero.id（已验证外键）。

hero_attribute.attribute_id → attribute.id（已验证外键）。

## hero_power

字段：hero_id (INTEGER), power_id (INTEGER)。

hero_power.power_id → superpower.id（已验证外键）。

hero_power.hero_id → superhero.id（已验证外键）。

## publisher

字段：id (INTEGER), publisher_name (TEXT)。

主键：id。

## race

字段：id (INTEGER), race (TEXT)。

主键：id。

## superhero

字段：id (INTEGER), superhero_name (TEXT), full_name (TEXT), gender_id (INTEGER), eye_colour_id (INTEGER), hair_colour_id (INTEGER), skin_colour_id (INTEGER), race_id (INTEGER), publisher_id (INTEGER), alignment_id (INTEGER), height_cm (INTEGER), weight_kg (INTEGER)。

主键：id。

superhero.skin_colour_id → colour.id（已验证外键）。

superhero.race_id → race.id（已验证外键）。

superhero.publisher_id → publisher.id（已验证外键）。

superhero.hair_colour_id → colour.id（已验证外键）。

superhero.gender_id → gender.id（已验证外键）。

superhero.eye_colour_id → colour.id（已验证外键）。

superhero.alignment_id → alignment.id（已验证外键）。

## superpower

字段：id (INTEGER), power_name (TEXT)。

主键：id。
