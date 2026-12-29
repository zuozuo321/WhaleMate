# 依次应用所有尚未执行的迁移。不能用删除数据库的方式升级。
MIGRATIONS = [
    """
CREATE TABLE conversations(id INTEGER PRIMARY KEY AUTOINCREMENT,title TEXT NOT NULL,updated REAL NOT NULL);
CREATE TABLE messages(
 id INTEGER PRIMARY KEY AUTOINCREMENT, cid INTEGER NOT NULL REFERENCES conversations ON DELETE CASCADE,
 role TEXT NOT NULL, content TEXT NOT NULL, created REAL NOT NULL, kind TEXT NOT NULL,
 parent INTEGER REFERENCES messages ON DELETE CASCADE, sticker TEXT, hits TEXT DEFAULT '[]',
 UNIQUE(parent));
CREATE INDEX timeline ON messages(cid,id);
CREATE TABLE memories(
 id INTEGER PRIMARY KEY AUTOINCREMENT, category TEXT NOT NULL, subject TEXT NOT NULL, content TEXT NOT NULL,
 importance INTEGER CHECK(importance BETWEEN 1 AND 5), created_at REAL, updated_at REAL,
 last_accessed_at REAL, access_count INTEGER DEFAULT 0, status TEXT NOT NULL,
 source_message_id INTEGER REFERENCES messages ON DELETE SET NULL, origin TEXT DEFAULT '手动');
CREATE INDEX by_subject ON memories(subject,status);
CREATE TABLE emotion_state(id INTEGER PRIMARY KEY CHECK(id=1), data TEXT);
CREATE TABLE emotion_history(
 id INTEGER PRIMARY KEY, source INTEGER UNIQUE REFERENCES messages ON DELETE SET NULL, created REAL, detail TEXT);
CREATE INDEX by_time ON emotion_history(created);
CREATE TABLE sticker_history(id INTEGER PRIMARY KEY, sticker TEXT, message INTEGER REFERENCES messages ON DELETE CASCADE);
CREATE TABLE settings(name TEXT PRIMARY KEY, value TEXT NOT NULL);
""",
    """
ALTER TABLE messages ADD COLUMN reusable INTEGER DEFAULT 1;
CREATE UNIQUE INDEX live_fact ON memories(subject) WHERE status='有效';
""",
]

# V2.0 采用第三版结构。点保留独立身份，来源通过关系表共享。
MIGRATIONS.append("""
CREATE TABLE space(id INTEGER PRIMARY KEY CHECK(id=1), turn INTEGER DEFAULT 0,
    shift REAL DEFAULT 0, high REAL DEFAULT 0, revision INTEGER DEFAULT 0,
    archive_rev INTEGER DEFAULT 0, synced INTEGER DEFAULT -1, fingerprint TEXT DEFAULT '');
INSERT INTO space(id,turn) SELECT 1, count(*) FROM emotion_history;
CREATE TABLE points(
 id INTEGER PRIMARY KEY AUTOINCREMENT, kind TEXT NOT NULL, summary TEXT NOT NULL, topic TEXT NOT NULL,
 entities TEXT DEFAULT '[]', event_time REAL, recorded REAL, phase TEXT, snapshot TEXT, importance INTEGER,
 trust TEXT DEFAULT '直接陈述', strength REAL, anchor REAL, u INTEGER, layer TEXT, lock TEXT DEFAULT '',
 rev INTEGER DEFAULT 1, enabled INTEGER DEFAULT 1, fact INTEGER UNIQUE REFERENCES memories ON DELETE CASCADE,
 unique_key TEXT UNIQUE, original TEXT DEFAULT '', chain INTEGER, result TEXT DEFAULT '');
CREATE INDEX by_layer ON points(enabled,layer,kind);
CREATE TABLE evidence(point INTEGER REFERENCES points ON DELETE CASCADE,
 msg INTEGER REFERENCES messages ON DELETE CASCADE, PRIMARY KEY(point,msg));
CREATE INDEX evidence_message ON evidence(msg);
CREATE TABLE links(parent INTEGER REFERENCES points ON DELETE CASCADE, child INTEGER REFERENCES points ON DELETE CASCADE,
 relation TEXT, weight REAL, PRIMARY KEY(parent,child,relation));
CREATE TABLE changes(id INTEGER PRIMARY KEY AUTOINCREMENT, point INTEGER REFERENCES points ON DELETE CASCADE,
 event TEXT, reason TEXT, at REAL, turn INTEGER, day TEXT, amount REAL, total REAL, detail TEXT, cause INTEGER,
 UNIQUE(point,event));
CREATE INDEX daily_cap ON changes(point,day,reason);
CREATE TABLE fragments(cid INTEGER PRIMARY KEY REFERENCES conversations ON DELETE CASCADE, topic TEXT, ids TEXT, last REAL, point INTEGER REFERENCES points ON DELETE CASCADE);
CREATE TABLE sessions_v2(cid INTEGER PRIMARY KEY REFERENCES conversations ON DELETE CASCADE, focus INTEGER REFERENCES points ON DELETE SET NULL);
CREATE TABLE reviews(id INTEGER PRIMARY KEY AUTOINCREMENT, signature TEXT UNIQUE, at REAL, day TEXT, automatic INTEGER, sources TEXT, created TEXT, note TEXT, mood REAL, attention REAL, changes TEXT);
CREATE TABLE review_slots(id INTEGER PRIMARY KEY AUTOINCREMENT, at REAL, day TEXT, automatic INTEGER);
CREATE TABLE turns(source INTEGER PRIMARY KEY REFERENCES messages ON DELETE CASCADE, num INTEGER UNIQUE, generation INTEGER DEFAULT 1, processed INTEGER DEFAULT 0, context TEXT DEFAULT '{}');
CREATE TABLE mood_feedback(id INTEGER PRIMARY KEY AUTOINCREMENT, at REAL, day TEXT, delta REAL, attention REAL, sources TEXT, event TEXT UNIQUE);
CREATE TABLE daily_mood(day TEXT PRIMARY KEY, count INTEGER, mood REAL, energy REAL);
CREATE TABLE suppression(signature TEXT PRIMARY KEY);
CREATE TRIGGER point_insert AFTER INSERT ON points BEGIN
 UPDATE space SET revision=revision+1,archive_rev=archive_rev+(new.layer='归档');
END;
CREATE TRIGGER point_change AFTER UPDATE ON points BEGIN
 UPDATE space SET revision=revision+1,archive_rev=archive_rev+(new.layer='归档' OR old.layer='归档');
END;
CREATE TRIGGER point_remove AFTER DELETE ON points BEGIN
 UPDATE space SET revision=revision+1,archive_rev=archive_rev+(old.layer='归档');
END;
""")
V2_TABLES = (
    "space",
    "points",
    "evidence",
    "links",
    "changes",
    "fragments",
    "sessions_v2",
    "reviews",
    "review_slots",
    "turns",
    "mood_feedback",
    "daily_mood",
    "suppression",
)

MIGRATIONS.append("""
CREATE TABLE audio_settings(id INTEGER PRIMARY KEY, body TEXT);
CREATE TABLE songs(id INTEGER PRIMARY KEY, body TEXT NOT NULL);
CREATE TABLE music_session(cid INTEGER PRIMARY KEY REFERENCES conversations ON DELETE CASCADE,
 song INTEGER REFERENCES songs ON DELETE CASCADE, position INTEGER DEFAULT 0, playback TEXT DEFAULT '{}');
CREATE TABLE voice_style(mid INTEGER PRIMARY KEY REFERENCES messages ON DELETE CASCADE, mood TEXT);
""")
