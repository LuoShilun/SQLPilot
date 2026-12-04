# codebase_community 数据库字典

来源为本机配置的只读数据库目录。此字典只描述开放的表、字段和关系。

## Domain vocabulary

Questions and answers: posts. Community members: users. Votes, badges and comments have separate tables. Edits and cross-references belong to postHistory and postLinks.

## badges

字段：Id (INTEGER), UserId (INTEGER), Name (TEXT), Date (DATETIME)。

主键：Id。

badges.UserId → users.Id（已验证外键）。

## comments

字段：Id (INTEGER), PostId (INTEGER), Score (INTEGER), Text (TEXT), CreationDate (DATETIME), UserId (INTEGER), UserDisplayName (TEXT)。

主键：Id。

comments.UserId → users.Id（已验证外键）。

comments.PostId → posts.Id（已验证外键）。

## postHistory

字段：Id (INTEGER), PostHistoryTypeId (INTEGER), PostId (INTEGER), RevisionGUID (TEXT), CreationDate (DATETIME), UserId (INTEGER), Text (TEXT), Comment (TEXT), UserDisplayName (TEXT)。

主键：Id。

postHistory.UserId → users.Id（已验证外键）。

postHistory.PostId → posts.Id（已验证外键）。

## postLinks

字段：Id (INTEGER), CreationDate (DATETIME), PostId (INTEGER), RelatedPostId (INTEGER), LinkTypeId (INTEGER)。

主键：Id。

postLinks.RelatedPostId → posts.Id（已验证外键）。

postLinks.PostId → posts.Id（已验证外键）。

## posts

字段：Id (INTEGER), PostTypeId (INTEGER), AcceptedAnswerId (INTEGER), CreaionDate (DATETIME), Score (INTEGER), ViewCount (INTEGER), Body (TEXT), OwnerUserId (INTEGER), LasActivityDate (DATETIME), Title (TEXT), Tags (TEXT), AnswerCount (INTEGER), CommentCount (INTEGER), FavoriteCount (INTEGER), LastEditorUserId (INTEGER), LastEditDate (DATETIME), CommunityOwnedDate (DATETIME), ParentId (INTEGER), ClosedDate (DATETIME), OwnerDisplayName (TEXT), LastEditorDisplayName (TEXT)。

主键：Id。

posts.ParentId → posts.Id（已验证外键）。

posts.OwnerUserId → users.Id（已验证外键）。

posts.LastEditorUserId → users.Id（已验证外键）。

## tags

字段：Id (INTEGER), TagName (TEXT), Count (INTEGER), ExcerptPostId (INTEGER), WikiPostId (INTEGER)。

主键：Id。

tags.ExcerptPostId → posts.Id（已验证外键）。

## users

字段：Id (INTEGER), Reputation (INTEGER), CreationDate (DATETIME), DisplayName (TEXT), LastAccessDate (DATETIME), WebsiteUrl (TEXT), Location (TEXT), AboutMe (TEXT), Views (INTEGER), UpVotes (INTEGER), DownVotes (INTEGER), AccountId (INTEGER), Age (INTEGER), ProfileImageUrl (TEXT)。

主键：Id。

## votes

字段：Id (INTEGER), PostId (INTEGER), VoteTypeId (INTEGER), CreationDate (DATE), UserId (INTEGER), BountyAmount (INTEGER)。

主键：Id。

votes.UserId → users.Id（已验证外键）。

votes.PostId → posts.Id（已验证外键）。
