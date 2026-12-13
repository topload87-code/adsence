from django.http import Http404
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.common.pagination import StandardPagination
from apps.wallet.models import LedgerEntry, LedgerJournal


def _entry_data(entry):
    return {
        'id': str(entry.pk),
        'journal_id': str(entry.journal_id),
        'type': entry.journal.journal_type,
        'side': entry.side,
        'amount': str(entry.amount),
        'currency': entry.currency,
        'created_at': entry.created_at,
        'source_type': entry.journal.source_type,
        'source_id': entry.journal.source_id,
        'description': entry.journal.metadata.get('description', ''),
        'reference': entry.journal.metadata.get('reference', ''),
        'admin_operation': entry.journal.metadata.get('admin_operation'),
        'admin_manual': entry.journal.metadata.get('admin_manual', False),
        'external_payment': entry.journal.metadata.get('external_payment'),
        'withdrawal_status': entry.journal.metadata.get('withdrawal_status'),
    }


class TransactionListView(APIView):
    def get(self, request):
        entries = LedgerEntry.objects.filter(
            account__wallet__user=request.user,
            journal__state__in=[LedgerJournal.State.POSTED, LedgerJournal.State.REVERSED],
        ).select_related('journal', 'account').order_by('-created_at', '-id')
        kind = request.query_params.get('type')
        if kind:
            entries = entries.filter(journal__journal_type=kind)
        currency = request.query_params.get('currency')
        if currency:
            entries = entries.filter(currency=currency.upper())
        paginator = StandardPagination()
        page = paginator.paginate_queryset(entries, request, view=self)
        return paginator.get_paginated_response([_entry_data(entry) for entry in page])


class TransactionDetailView(APIView):
    def get(self, request, entry_id):
        entry = LedgerEntry.objects.filter(
            pk=entry_id,
            account__wallet__user=request.user,
            journal__state__in=[LedgerJournal.State.POSTED, LedgerJournal.State.REVERSED],
        ).select_related('journal', 'account').first()
        if entry is None:
            raise Http404
        return Response(_entry_data(entry))
