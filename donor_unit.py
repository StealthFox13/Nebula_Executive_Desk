"""Run donor module operations inside the host's receipt transaction."""


class NestedTransactions:
    def __init__(self, db):
        self.db=db
        self.stack=[]
        self.number=0

    def execute(self,sql,args=()):
        if sql.strip().upper() in {"BEGIN IMMEDIATE","BEGIN"}:
            self.start()
            return
        return self.db.execute(sql,args)

    def executescript(self,script):
        # Only first-party donor initializers call this with fixed CREATE statements.
        for statement in script.split(";"):
            if statement.strip():
                self.db.execute(statement)

    def start(self):
        self.number+=1
        name=f"donor_{self.number}"
        self.db.execute(f"SAVEPOINT {name}")
        self.stack.append(name)

    def commit(self):
        if self.stack:
            self.db.execute("RELEASE "+self.stack.pop())

    def rollback(self):
        if self.stack:
            name=self.stack[-1]
            self.db.execute("ROLLBACK TO "+name)
            self.commit()

    def __enter__(self):
        self.start()
        return self

    def __exit__(self,kind,_value,_traceback):
        self.rollback() if kind else self.commit()
