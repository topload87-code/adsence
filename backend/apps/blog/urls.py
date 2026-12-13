from django.urls import path

from apps.blog.views import BlogPostDetailView, BlogPostListView

urlpatterns = [
    path('blog/posts/', BlogPostListView.as_view(), name='blog-post-list'),
    path('blog/posts/<slug:slug>/', BlogPostDetailView.as_view(), name='blog-post-detail'),
]
