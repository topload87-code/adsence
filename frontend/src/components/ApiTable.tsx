import { useMemo, useState } from 'react';
import type { ReactNode } from 'react';
import type { UseQueryResult } from '@tanstack/react-query';
import { Button, EmptyState, Notice } from './Primitives';
import type { ApiPage } from '../lib/api';
import { getApiErrorMessage } from '../lib/api';

export type ApiColumn<T> = {
  key: string;
  label: string;
  render: (item: T) => ReactNode;
};

export function ApiTable<T>({
  query,
  columns,
  page,
  onPageChange,
  rowKey,
  searchPlaceholder = 'Search this page',
  emptyTitle = 'No records found',
}: {
  query: UseQueryResult<ApiPage<T>, Error>;
  columns: ApiColumn<T>[];
  page: number;
  onPageChange: (page: number) => void;
  rowKey: (item: T) => string;
  searchPlaceholder?: string;
  emptyTitle?: string;
}) {
  const [search, setSearch] = useState('');
  const rows = useMemo(() => {
    const needle = search.trim().toLocaleLowerCase();
    return (query.data?.results ?? []).filter((item) => {
      if (!needle) return true;
      return JSON.stringify(item).toLocaleLowerCase().includes(needle);
    });
  }, [columns, query.data?.results, search]);

  if (query.isLoading) return <div className="table-state" role="status">Loading records…</div>;
  if (query.isError) return <Notice kind="error">{getApiErrorMessage(query.error)}</Notice>;
  return (
    <div className="table-content">
      <label className="table-search">
        <span className="sr-only">{searchPlaceholder}</span>
        <input value={search} onChange={(event) => setSearch(event.target.value)} placeholder={searchPlaceholder} />
      </label>
      {rows.length ? (
        <div className="table-scroll">
          <table className="data-table">
            <thead><tr>{columns.map((column) => <th key={column.key}>{column.label}</th>)}</tr></thead>
            <tbody>{rows.map((item) => <tr key={rowKey(item)}>{columns.map((column) => <td key={column.key}>{column.render(item)}</td>)}</tr>)}</tbody>
          </table>
        </div>
      ) : <EmptyState title={search ? 'No matching records' : emptyTitle} />}
      <div className="table-pagination" aria-label="Pagination">
        <span>{query.data?.count ?? 0} records</span>
        <div>
          <Button type="button" variant="outline" disabled={!query.data?.previous || query.isFetching} onClick={() => onPageChange(Math.max(1, page - 1))}>Previous</Button>
          <span>Page {page}</span>
          <Button type="button" variant="outline" disabled={!query.data?.next || query.isFetching} onClick={() => onPageChange(page + 1)}>Next</Button>
        </div>
      </div>
    </div>
  );
}
