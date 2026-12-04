# card_games 数据库字典

来源为本机配置的只读数据库目录。此字典只描述开放的表、字段和关系。

## Domain vocabulary

Card printing and attributes: cards. Sets or editions: sets. Format legality: legalities. Rules clarifications: rulings. Localized card data: foreign_data.

## cards

字段：id (INTEGER), artist (TEXT), asciiName (TEXT), availability (TEXT), borderColor (TEXT), cardKingdomFoilId (TEXT), cardKingdomId (TEXT), colorIdentity (TEXT), colorIndicator (TEXT), colors (TEXT), convertedManaCost (REAL), duelDeck (TEXT), edhrecRank (INTEGER), faceConvertedManaCost (REAL), faceName (TEXT), flavorName (TEXT), flavorText (TEXT), frameEffects (TEXT), frameVersion (TEXT), hand (TEXT), hasAlternativeDeckLimit (INTEGER), hasContentWarning (INTEGER), hasFoil (INTEGER), hasNonFoil (INTEGER), isAlternative (INTEGER), isFullArt (INTEGER), isOnlineOnly (INTEGER), isOversized (INTEGER), isPromo (INTEGER), isReprint (INTEGER), isReserved (INTEGER), isStarter (INTEGER), isStorySpotlight (INTEGER), isTextless (INTEGER), isTimeshifted (INTEGER), keywords (TEXT), layout (TEXT), leadershipSkills (TEXT), life (TEXT), loyalty (TEXT), manaCost (TEXT), mcmId (TEXT), mcmMetaId (TEXT), mtgArenaId (TEXT), mtgjsonV4Id (TEXT), mtgoFoilId (TEXT), mtgoId (TEXT), multiverseId (TEXT), name (TEXT), number (TEXT), originalReleaseDate (TEXT), originalText (TEXT), originalType (TEXT), otherFaceIds (TEXT), power (TEXT), printings (TEXT), promoTypes (TEXT), purchaseUrls (TEXT), rarity (TEXT), scryfallId (TEXT), scryfallIllustrationId (TEXT), scryfallOracleId (TEXT), setCode (TEXT), side (TEXT), subtypes (TEXT), supertypes (TEXT), tcgplayerProductId (TEXT), text (TEXT), toughness (TEXT), type (TEXT), types (TEXT), uuid (TEXT), variations (TEXT), watermark (TEXT)。

主键：id。

## foreign_data

字段：id (INTEGER), flavorText (TEXT), language (TEXT), multiverseid (INTEGER), name (TEXT), text (TEXT), type (TEXT), uuid (TEXT)。

主键：id。

foreign_data.uuid → cards.uuid（已验证外键）。

## legalities

字段：id (INTEGER), format (TEXT), status (TEXT), uuid (TEXT)。

主键：id。

legalities.uuid → cards.uuid（已验证外键）。

## rulings

字段：id (INTEGER), date (DATE), text (TEXT), uuid (TEXT)。

主键：id。

rulings.uuid → cards.uuid（已验证外键）。

## set_translations

字段：id (INTEGER), language (TEXT), setCode (TEXT), translation (TEXT)。

主键：id。

set_translations.setCode → sets.code（已验证外键）。

## sets

字段：id (INTEGER), baseSetSize (INTEGER), block (TEXT), booster (TEXT), code (TEXT), isFoilOnly (INTEGER), isForeignOnly (INTEGER), isNonFoilOnly (INTEGER), isOnlineOnly (INTEGER), isPartialPreview (INTEGER), keyruneCode (TEXT), mcmId (INTEGER), mcmIdExtras (INTEGER), mcmName (TEXT), mtgoCode (TEXT), name (TEXT), parentCode (TEXT), releaseDate (DATE), tcgplayerGroupId (INTEGER), totalSetSize (INTEGER), type (TEXT)。

主键：id。
