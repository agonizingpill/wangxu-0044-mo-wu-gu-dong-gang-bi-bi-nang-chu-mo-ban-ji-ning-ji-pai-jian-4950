-- 拟合任务增加 running 状态，使 worker 可原子认领后在独立事务里取样、拟合与转册。
ALTER TABLE jobs DROP CONSTRAINT jobs_status_check;
ALTER TABLE jobs ADD CONSTRAINT jobs_status_check
    CHECK (status IN ('queued', 'running', 'succeeded', 'failed'));
