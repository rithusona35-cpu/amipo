import sqlite3

conn = sqlite3.connect('data/database/institution.db')
cur = conn.cursor()

def run_q(name, cond):
    where = f' WHERE {cond}' if cond else ''
    sql = f"SELECT COUNT(*), GROUP_CONCAT(student_id || ':' || cgpa) FROM students{where}"
    cur.execute(sql)
    cnt, items = cur.fetchone()
    print(f"{name:10} | count={cnt:2} | {items}")

run_q('total', '')
run_q('== 8.0', 'cgpa = 8.0')
run_q('> 8.0', 'cgpa > 8.0')
run_q('>= 8.0', 'cgpa >= 8.0')
run_q('< 8.0', 'cgpa < 8.0')
run_q('<= 8.0', 'cgpa <= 8.0')
run_q('> 7.99', 'cgpa > 7.99')
run_q('< 7.99', 'cgpa < 7.99')
run_q('> 8.01', 'cgpa > 8.01')
run_q('< 8.01', 'cgpa < 8.01')

