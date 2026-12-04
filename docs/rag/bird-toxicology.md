# toxicology 数据库字典

来源为本机配置的只读数据库目录。此字典只描述开放的表、字段和关系。

## Domain vocabulary

Compounds: molecule. Atoms within compounds: atom. Bond metadata: bond. Atom-to-bond connectivity: connected. Element vocabulary: element.

## atom

字段：atom_id (TEXT), molecule_id (TEXT), element (TEXT)。

主键：atom_id。

atom.molecule_id → molecule.molecule_id（已验证外键）。

## bond

字段：bond_id (TEXT), molecule_id (TEXT), bond_type (TEXT)。

主键：bond_id。

bond.molecule_id → molecule.molecule_id（已验证外键）。

## connected

字段：atom_id (TEXT), atom_id2 (TEXT), bond_id (TEXT)。

主键：atom_id, atom_id2。

connected.bond_id → bond.bond_id（已验证外键）。

connected.atom_id2 → atom.atom_id（已验证外键）。

connected.atom_id → atom.atom_id（已验证外键）。

## element

字段：element_id (TEXT), element_name (TEXT)。

主键：element_id。

## molecule

字段：molecule_id (TEXT), label (TEXT)。

主键：molecule_id。
