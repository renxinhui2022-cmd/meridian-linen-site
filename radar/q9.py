import sqlite3
c=sqlite3.connect(r"data/radar.db")
print(c.execute("select source,count(*),sum(case when email<>'' then 1 else 0 end) from leads group by source").fetchall())
for r in c.execute("select score,org,email,website,hits from leads where source='buyer' order by score desc limit 10"): print(r)
