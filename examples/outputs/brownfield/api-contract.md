# OpenAPI 3.1 Contract Specification

```yaml
openapi: 3.1.0
info:
  title: Scalable URL Shortener Service
  version: 1.1.0
  description: Production-grade URL shortener with REST APIs, relational persistence, cache-aside acceleration, and asynchronous click analytics.
paths:
  /health:
    get:
      summary: Service health, cache metrics, and queue readiness
      operationId: healthCheck
      responses:
        "200":
          description: Service is healthy
  /api/v1/urls:
    post:
      summary: Create a new shortened URL
      operationId: createShortUrl
      requestBody:
        required: true
        content:
          application/json:
            schema:
              $ref: "#/components/schemas/CreateURLRequest"
      responses:
        "201":
          description: Short URL created
          content:
            application/json:
              schema:
                $ref: "#/components/schemas/CreateURLResponse"
        "409":
          description: Custom alias already in use
        "422":
          description: Validation error (invalid URL or alias format)
  /r/{code}:
    get:
      summary: Redirect short code to destination URL
      operationId: redirectShortUrl
      parameters:
        - name: code
          in: path
          required: true
          schema:
            type: string
      responses:
        "307":
          description: Temporary redirect to original URL
          headers:
            Location:
              schema:
                type: string
            X-Cache:
              schema:
                type: string
                enum: [HIT, MISS]
        "404":
          description: Short URL not found
        "410":
          description: Short URL has expired
  /api/v1/urls/{code}/analytics:
    get:
      summary: Retrieve aggregated click analytics and cache telemetry
      operationId: getUrlAnalytics
      parameters:
        - name: code
          in: path
          required: true
          schema:
            type: string
      responses:
        "200":
          description: Analytics payload
          content:
            application/json:
              schema:
                $ref: "#/components/schemas/AnalyticsResponse"
        "404":
          description: Short URL not found
  /api/v1/urls/{code}:
    delete:
      summary: Deactivate short URL and invalidate cache entry
      operationId: deleteShortUrl
      parameters:
        - name: code
          in: path
          required: true
          schema:
            type: string
      responses:
        "204":
          description: Short URL deactivated and evicted from cache
        "404":
          description: Short URL not found
components:
  schemas:
    CreateURLRequest:
      type: object
      required: [url]
      properties:
        url:
          type: string
          format: uri
          example: "https://docs.example.com/platform/overview"
        custom_alias:
          type: string
          minLength: 3
          maxLength: 32
          example: "example-docs"
        expires_in_seconds:
          type: integer
          minimum: 1
          maximum: 31536000
          example: 86400
    CreateURLResponse:
      type: object
      required: [code, short_path, original_url, created_at]
      properties:
        code:
          type: string
        short_path:
          type: string
        original_url:
          type: string
        created_at:
          type: string
          format: date-time
        expires_at:
          type: string
          format: date-time
          nullable: true
    AnalyticsResponse:
      type: object
      required: [code, original_url, click_count, unique_visitors, created_at]
      properties:
        code:
          type: string
        original_url:
          type: string
        click_count:
          type: integer
        unique_visitors:
          type: integer
        created_at:
          type: string
          format: date-time
        expires_at:
          type: string
          format: date-time
          nullable: true
        last_clicked_at:
          type: string
          format: date-time
          nullable: true
        top_user_agents:
          type: object
          additionalProperties:
            type: integer
        cache_stats:
          type: object
```
