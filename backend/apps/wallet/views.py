from django.http import Http404
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.common.pagination import StandardPagination
from apps.wallet.models import LedgerEntry, LedgerJournal, Wallet
from apps.wallet.services import wallet_balances


class WalletListView(APIView):
    def get(self, request):
        wallets = Wallet.objects.filter(user=request.user).order_by('currency')
        return Response([
            {
                'id': str(wallet.pk),
                'currency': wallet.currency,
                'status': wallet.status,
                **{key: str(value) for key, value in wallet_balances(wallet).items()},
            }
            for wallet in wallets
        ])


class WalletLedgerView(APIView):
    def get(self, request, wallet_id):
        wallet = Wallet.objects.filter(pk=wallet_id, user=request.user).first()
        if wallet is None:
            raise Http404
        entries = LedgerEntry.objects.filter(
            account__wallet=wallet,
            journal__state__in=[LedgerJournal.State.POSTED, LedgerJournal.State.REVERSED],
        ).select_related('journal', 'account').order_by('-created_at', '-id')
        paginator = StandardPagination()
        page = paginator.paginate_queryset(entries, request, view=self)
        return paginator.get_paginated_response([
            {
                'id': str(entry.pk),
                'journal_id': str(entry.journal_id),
                'type': entry.journal.journal_type,
                'side': entry.side,
                'amount': str(entry.amount),
                'currency': entry.currency,
                'account': entry.account.account_type,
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
            for entry in page
        ])
