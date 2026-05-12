# FastAPI Docs QA Evaluation Set

## 概念型 10 题

1. FastAPI 为什么强调基于 Python type hints？
2. FastAPI 里的 dependency injection 是什么？
3. `response_model` 的作用是什么？
4. `BackgroundTasks` 适合解决什么问题？
5. FastAPI 里的 middleware 和 dependency 有什么区别？
6. `APIRouter` 主要用来解决什么问题？
7. FastAPI 的数据校验能力主要依赖什么？
8. 为什么官方建议在部署时关注 worker process 数量？
9. `lifespan` 机制解决了什么场景？
10. 为什么 FastAPI 可以自动生成 OpenAPI 文档？

## 用法型 10 题

11. 如何在 FastAPI 中读取 path parameters？
12. 如何定义 query parameters 并设置默认值？
13. 如何使用 Pydantic model 作为请求体？
14. 如何给接口添加 tags 和 summary？
15. 如何把多个路由拆到不同的 `APIRouter`？
16. 如何在 FastAPI 中启用 CORS？
17. 如何声明并使用 dependencies？
18. 如何返回自定义状态码？
19. 如何在 FastAPI 中使用 `BackgroundTasks`？
20. 如何使用 Uvicorn 运行生产环境应用？

## 排错型 10 题

21. 为什么我的同步阻塞代码会拖慢整个应用？
22. 为什么接口没有出现在自动生成的文档里？
23. 为什么请求体校验失败时会返回 422？
24. 为什么部署时只开一个进程可能不够？
25. 为什么在容器里运行时需要注意 startup 和 restart？
26. 为什么依赖函数里抛异常会影响接口响应？
27. 为什么跨域请求会被浏览器拦截？
28. 为什么 `response_model` 返回的数据字段和预期不一致？
29. 为什么把所有逻辑都写在一个 `main.py` 会越来越难维护？
30. 如果我问 Flask 插件生态问题，为什么这个系统应该拒答？

