"""Collect the first SEEK search page for each target title, without a database."""
import argparse
import json
import time
from pathlib import Path
from tempfile import TemporaryDirectory
from urllib.parse import urlencode

from scrapy import Request
from scrapy.crawler import CrawlerProcess
from scrapy.exceptions import CloseSpider
from scrapy.spidermiddlewares.httperror import HttpError
from SeekSpider.spiders.seek import SeekSpider

from job_filters import CLOUD_SECURITY_TITLES

TITLES = [
    "AWS Cloud Engineer", "Cloud Engineer", "Junior DevOps Engineer", "DevOps Engineer",
    "Site Reliability Engineer", "Cloud Support Engineer", "Cloud Support Associate",
    "Platform Engineer", "Cloud Operations Engineer", "Infrastructure Automation Engineer",
    "CI/CD Engineer", "Observability Engineer", "Junior Cloud Architect",
    *CLOUD_SECURITY_TITLES,
    "Infrastructure Engineer", "Systems Engineer", "Linux System Administrator",
    "ICT Systems Administrator", "IT Operations Engineer", "IT Operations Analyst",
    "Production Support Engineer", "Application Support Engineer", "Infrastructure Support Engineer",
    "Technical Support Engineer",
    "IT Support Engineer", "Level 2 Support Engineer", "Level 3 Support Engineer", "NOC Engineer",
    "NOC Analyst", "MSP Systems Engineer", "ICT Support Officer", "Service Desk Analyst",
    "Desktop Support Engineer", "Data Center Technician", "IT Field Services Engineer",
    "Junior AI Engineer", "MLOps Engineer", "AI Infrastructure Engineer", "GenAI Engineer",
    "AI Platform Engineer", "LLMOps Engineer",
]


class SearchProgress:
    def __init__(self, path=None):
        self.path = path
        self.started_at = time.time()
        self.completed = 0
        self.last_query = ""
        self.known_ids = set()
        self.discovered_jobs = 0
        self.recent_new_jobs = []
        self.error = ""

    def record_page(self, query, items):
        new_items = []
        preview = []
        for item in items:
            job_id = str(item["job_id"])
            if job_id in self.known_ids:
                continue
            self.known_ids.add(job_id)
            new_items.append(item)
            if len(preview) < 4 and item.get("job_title"):
                preview.append({field: str(item.get(field) or "")[:180]
                                for field in ("job_title", "business_name", "area")})
        self.discovered_jobs += len(new_items)
        self.recent_new_jobs = (preview + self.recent_new_jobs)[:4]
        self.completed += 1
        self.last_query = query
        self.save("running")
        return new_items

    def save(self, status, added_job_ids=()):
        if not self.path:
            return
        temporary = self.path.with_suffix(".tmp")
        temporary.write_text(json.dumps({
            "status": status, "completed": self.completed, "total": len(TITLES),
            "new_jobs": len(added_job_ids), "added_job_ids": list(added_job_ids),
            "started_at": self.started_at, "updated_at": time.time(),
            "discovered_jobs": self.discovered_jobs, "last_query": self.last_query,
            "recent_new_jobs": self.recent_new_jobs,
            "error": self.error,
        }, ensure_ascii=False), encoding="utf-8")
        temporary.replace(self.path)


class TargetedSeek(SeekSpider):
    name = "targeted_seek"

    def __init__(self, progress=None, **kwargs):
        super().__init__(**kwargs)
        self.progress = progress if progress is not None else SearchProgress()

    def start_requests(self):
        yield self.search_request(TITLES[0])

    def search_request(self, title):
        params = {"siteKey": "AU-Main", "sourcesystem": "houston", "where": "Australia",
                  "keywords": title, "page": 1, "locale": "en-AU"}
        return Request(self.base_url + "?" + urlencode(params), headers=self.headers,
                       cb_kwargs={"query": title}, errback=self.search_failed)

    def search_failed(self, failure):
        if failure.check(HttpError):
            status = failure.value.response.status
            if status == 403:
                self.progress.error = "SEEK a refusé la collecte (HTTP 403)."
                raise CloseSpider("seek_forbidden")
            self.progress.error = f"SEEK a renvoyé une erreur HTTP {status}."
        else:
            self.progress.error = "La connexion à SEEK a échoué."
            self.logger.warning("Erreur de connexion SEEK : %s", failure.getErrorMessage())
        raise CloseSpider("seek_request_failed")

    def parse(self, response, query):
        try:
            jobs = json.loads(response.body)["data"]
            if not isinstance(jobs, list):
                raise ValueError("La liste des offres est absente.")
            items = []
            for job in jobs:
                item = dict(self.parse_job(job).meta["item"])
                item["region"] = "Australia"
                item["query"] = query
                items.append(item)
        except (AttributeError, KeyError, TypeError, ValueError) as exc:
            self.progress.error = "SEEK a renvoyé des résultats illisibles."
            raise CloseSpider("seek_invalid_response") from exc
        new_items = self.progress.record_page(query, items)
        yield from new_items if self.progress.path else items
        if self.progress.completed < len(TITLES):
            yield self.search_request(TITLES[self.progress.completed])

    def closed(self, reason):
        pass  # No database or AI processing during this export.


def index_jobs(path):
    jobs = {}
    if path.is_file():
        with path.open(encoding="utf-8") as feed:
            for line in feed:
                if line.strip():
                    job = json.loads(line)
                    jobs.setdefault(str(job["job_id"]), job)
    return jobs


def publish_feed(staged, output, merge):
    if not merge:
        staged.replace(output)
        return []
    existing = index_jobs(output)
    new = {job_id: job for job_id, job in index_jobs(staged).items() if job_id not in existing}
    if not new:
        return []
    existing.update(new)
    with staged.open("w", encoding="utf-8") as feed:
        for job in existing.values():
            feed.write(json.dumps(job, ensure_ascii=False) + "\n")
    staged.replace(output)
    return list(new)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output", type=Path, help="Fichier JSONL de sortie")
    parser.add_argument("--merge", action="store_true", help="Conserver les offres précédentes et suivre la progression locale")
    parser.add_argument("--fallback-indeed", action="store_true", help="Utiliser Indeed AU si SEEK refuse la collecte")
    args = parser.parse_args()
    if args.fallback_indeed and not args.merge:
        parser.error("--fallback-indeed exige --merge")
    args.output.parent.mkdir(parents=True, exist_ok=True)
    progress = SearchProgress(args.output.with_suffix(".search.json") if args.merge else None)
    progress.save("running")
    try:
        if args.merge:
            progress.known_ids.update(index_jobs(args.output))
        # Keep the existing feed readable until all searches have succeeded.
        with TemporaryDirectory(dir=args.output.parent, prefix=".seekspider-") as work:
            staged = Path(work) / "jobs.jsonl"
            staged.touch()
            process = CrawlerProcess({"ITEM_PIPELINES": {},
                "FEEDS": {staged: {"format": "jsonlines", "overwrite": True}},
                "DOWNLOAD_DELAY": 2, "CONCURRENT_REQUESTS_PER_DOMAIN": 1,
                "DOWNLOAD_TIMEOUT": 25, "CLOSESPIDER_TIMEOUT": 360,
                "LOG_LEVEL": "INFO", "TELNETCONSOLE_ENABLED": False})
            crawler = process.create_crawler(TargetedSeek)
            process.crawl(crawler, progress=progress)
            process.start()
            reason = crawler.stats.get_value("finish_reason")
            fallback = args.fallback_indeed and reason == "seek_forbidden"
            if not fallback:
                if progress.completed != len(TITLES) or reason != "finished":
                    raise ValueError(progress.error or "Collecte SEEK incomplète ; export précédent conservé.")
                added_job_ids = publish_feed(staged, args.output, args.merge)
                progress.save("finished", added_job_ids)
    except Exception:
        progress.save("failed")
        raise

    if fallback:
        from indeed_search import main as search_indeed

        print(progress.error, flush=True)
        search_indeed([str(args.output), "--merge"], seek_error=progress.error)


if __name__ == "__main__":
    main()

