from django.http import Http404
from django.utils import timezone
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.blog.models import BlogPost
from apps.common.pagination import StandardPagination


def _post_data(post):
    return {
        'id': str(post.pk),
        'title': post.title,
        'slug': post.slug,
        'excerpt': post.excerpt,
        'content': post.content,
        'category': post.category.name if post.category_id else None,
        'published_at': post.published_at,
    }


class BlogPostListView(APIView):
    permission_classes = []

    def get(self, request):
        items = BlogPost.objects.filter(status=BlogPost.Status.PUBLISHED, published_at__lte=timezone.now()).select_related('category')
        category = request.query_params.get('category')
        if category:
            items = items.filter(category__slug=category)
        paginator = StandardPagination()
        page = paginator.paginate_queryset(items, request, view=self)
        return paginator.get_paginated_response([_post_data(item) for item in page])


class BlogPostDetailView(APIView):
    permission_classes = []

    def get(self, request, slug):
        post = BlogPost.objects.filter(
            slug=slug,
            status=BlogPost.Status.PUBLISHED,
            published_at__lte=timezone.now(),
        ).select_related('category').first()
        if post is None:
            raise Http404
        return Response(_post_data(post))
