.PHONY: up test down
up:     ## postgres + api + web on http://localhost:8080
	docker compose up -d --build web
test:
	docker compose run --rm --build tests
down:
	docker compose down
