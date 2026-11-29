import { type Dispatch, useEffect } from 'react'
import { StepHeader } from '../../../shared/ui/StepHeader'
import { StepContainer } from '../../../shared/ui/StepContainer'
import { LoadingPanel } from '../../../shared/ui/LoadingPanel'
import { ErrorBanner } from '../../../shared/ui/ErrorBanner'
import { EmptyState } from '../../../shared/ui/EmptyState'
import { isApiError } from '../../../shared/api/errors'
import { compareLaws, splitLaw, suggestDeliberations } from '../api'
import type { Field23Action, Field23State } from '../state/reducer'
import type { DeliberationCandidateOut } from '../types'

interface Props {
  state: Field23State
  dispatch: Dispatch<Field23Action>
}

function sourceLabel(source: string): string {
  return source === 'archive' ? 'Αρχείο OpenGov' : 'OpenGov'
}

function isInFlight(status: Field23State['splitInitialStatus']): boolean {
  return status === 'idle' || status === 'loading'
}

export function Step2Split({ state, dispatch }: Props) {
  async function suggestFromHeader(
    organizationRaw: string | null,
    titleRaw: string | null,
    signal?: AbortSignal,
  ) {
    dispatch({ type: 'DELIBERATION_SUGGEST_LOADING' })
    try {
      const suggestion = await suggestDeliberations(
        { organization_raw: organizationRaw, title_raw: titleRaw },
        signal,
      )
      if (signal?.aborted) return
      dispatch({
        type: 'DELIBERATION_SUGGEST_SUCCESS',
        organizationRaw: suggestion.organization_raw,
        titleRaw: suggestion.title_raw,
        matchedOrganization: suggestion.matched_organization,
        candidates: suggestion.candidates,
      })
    } catch (e) {
      if (signal?.aborted) return
      dispatch({
        type: 'DELIBERATION_SUGGEST_ERROR',
        error: isApiError(e) ? e.userMessage() : 'Αποτυχία πρότασης διαβούλευσης.',
      })
    }
  }

  async function splitInitial(signal?: AbortSignal) {
    if (!state.initialFile) return
    dispatch({ type: 'SPLIT_INITIAL_LOADING' })
    try {
      const res = await splitLaw(state.initialFile, signal)
      if (signal?.aborted) return
      dispatch({
        type: 'SPLIT_INITIAL_SUCCESS',
        articles: res.articles,
        organizationRaw: res.organization_raw,
        titleRaw: res.title_raw,
      })

      if (res.organization_raw || res.title_raw) {
        await suggestFromHeader(res.organization_raw, res.title_raw, signal)
      }
    } catch (e) {
      if (signal?.aborted) return
      dispatch({ type: 'SPLIT_INITIAL_ERROR', error: isApiError(e) ? e.userMessage() : 'Σφάλμα' })
    }
  }

  async function splitFinal(signal?: AbortSignal) {
    if (!state.finalFile) return
    dispatch({ type: 'SPLIT_FINAL_LOADING' })
    try {
      const res = await splitLaw(state.finalFile, signal)
      if (signal?.aborted) return
      dispatch({ type: 'SPLIT_FINAL_SUCCESS', articles: res.articles })
    } catch (e) {
      if (signal?.aborted) return
      dispatch({ type: 'SPLIT_FINAL_ERROR', error: isApiError(e) ? e.userMessage() : 'Σφάλμα' })
    }
  }

  // eslint-disable-next-line react-hooks/exhaustive-deps
  useEffect(() => {
    const controller = new AbortController()
    const { signal } = controller

    async function runSplitWorkflow() {
      if (isInFlight(state.splitInitialStatus)) {
        await splitInitial(signal)
      } else if (
        (state.extractedOrganization || state.extractedTitle) &&
        isInFlight(state.deliberationStatus)
      ) {
        await suggestFromHeader(state.extractedOrganization, state.extractedTitle, signal)
      }
      if (signal.aborted) return
      if (isInFlight(state.splitFinalStatus)) {
        await splitFinal(signal)
      }
    }

    void runSplitWorkflow()
    return () => controller.abort()
  }, [])

  const bothReady = state.splitInitialStatus === 'ready' && state.splitFinalStatus === 'ready'
  const isLoading =
    state.splitInitialStatus === 'loading' ||
    state.splitFinalStatus === 'loading' ||
    state.compareStatus === 'loading'

  async function runCompareAndContinue() {
    if (!bothReady || state.compareStatus === 'loading') return
    dispatch({ type: 'COMPARE_LOADING' })
    try {
      const res = await compareLaws({
        initial_law_articles: state.initialArticles,
        final_law_articles: state.finalArticles,
        normalize_before_diff: true,
      })
      dispatch({ type: 'COMPARE_SUCCESS', diffs: res.diffs })
      dispatch({ type: 'GO_TO_STEP', step: 3 })
    } catch (e) {
      dispatch({ type: 'COMPARE_ERROR', error: isApiError(e) ? e.userMessage() : 'Σφάλμα' })
    }
  }

  function selectCandidate(candidate: DeliberationCandidateOut) {
    dispatch({
      type: 'SELECT_DELIBERATION',
      deliberation: {
        post_id: candidate.post_id,
        site_id: candidate.site_id,
        title: candidate.title,
        site_name: candidate.site_name,
        permalink: candidate.permalink,
        archive_site_slug: candidate.archive_site_slug ?? null,
      },
    })
  }

  return (
    <>
      <div className="step-header--standalone">
        <StepHeader title="Διαχωρισμός Άρθρων" stepNumber={2} totalSteps={4} />
      </div>
      <StepContainer
        onBack={() => dispatch({ type: 'GO_TO_STEP', step: 1 })}
        onNext={() => {
          void runCompareAndContinue()
        }}
        nextDisabled={!bothReady}
        isLoading={isLoading}
      >
        <div className="field23-split-layout">
          <section className="field23-deliberation-suggest" aria-live="polite">
            <header className="field23-deliberation-suggest__header">
              <h3 className="field23-deliberation-suggest__heading">
                Πρόταση διαβούλευσης OpenGov
              </h3>
              <p className="field23-deliberation-suggest__lede">
                Επιλέξτε τη διαβούλευση που αντιστοιχεί στο σχέδιο νόμου.
              </p>
            </header>

            {(state.deliberationStatus === 'idle' || state.deliberationStatus === 'loading') && (
              <LoadingPanel message="Αναζήτηση διαβούλευσης στο OpenGov…" />
            )}

            {state.deliberationStatus === 'error' && state.deliberationError && (
              <ErrorBanner
                message={state.deliberationError}
                onRetry={() => {
                  void splitInitial()
                }}
              />
            )}

            {(state.extractedOrganization || state.extractedTitle) && (
              <dl className="field23-deliberation-meta">
                {state.extractedOrganization && (
                    <div className="field23-deliberation-chip">
                      <dt>Φορεας</dt>
                      <dd>{state.extractedOrganization}</dd>
                    </div>
                )}
                {state.extractedTitle && (
                    <div className="field23-deliberation-chip field23-deliberation-chip--wide">
                      <dt>Τιτλος</dt>
                      <dd>{state.extractedTitle}</dd>
                    </div>
                )}
              </dl>
            )}

            {state.deliberationStatus === 'ready' && state.deliberationCandidates.length === 0 && (
              <p className="hint-text">
                Δεν βρέθηκε διαβούλευση με επαρκή ομοιότητα τίτλου στο OpenGov API.
              </p>
            )}

            {state.deliberationCandidates.length > 0 && (
              <ul className="field23-deliberation-list">
                {state.deliberationCandidates.map((candidate) => {
                  const selected =
                    state.selectedDeliberation?.post_id === candidate.post_id &&
                    state.selectedDeliberation?.site_id === candidate.site_id
                  return (
                    <li key={`${candidate.site_id}-${candidate.post_id}`}>
                      <button
                        type="button"
                        className={
                          selected
                            ? 'field23-deliberation-card field23-deliberation-card--selected'
                            : 'field23-deliberation-card'
                        }
                        onClick={() => selectCandidate(candidate)}
                      >
                        <span className="field23-deliberation-card__title">{candidate.title}</span>
                        <span className="field23-deliberation-card__footer">
                          <span className="field23-deliberation-card__meta">
                            {candidate.site_name || 'Άγνωστος φορέας'} · {sourceLabel(candidate.source)}
                          </span>
                          {candidate.permalink && (
                            <a
                              className="field23-deliberation-card__link"
                              href={candidate.permalink}
                              target="_blank"
                              rel="noreferrer"
                              onClick={(e) => e.stopPropagation()}
                            >
                              Άνοιγμα
                            </a>
                          )}
                        </span>
                      </button>
                    </li>
                  )
                })}
              </ul>
            )}
          </section>

          <div className="split-results split-results--wide">
            <div className="split-results__col split-results__col--wide">
              <h3>Αρχικός Νόμος</h3>
              {state.splitInitialStatus === 'loading' && <LoadingPanel message="Διαχωρισμός…" />}
              {state.splitInitialError && (
                <ErrorBanner
                  message={state.splitInitialError}
                  onRetry={() => {
                    void splitInitial()
                  }}
                />
              )}
              {state.splitInitialStatus === 'ready' &&
                (state.initialArticles.length === 0 ? (
                  <EmptyState message="Δεν βρέθηκαν άρθρα." />
                ) : (
                  <ArticlePreview articles={state.initialArticles} />
                ))}
            </div>
            <div className="split-results__col split-results__col--wide">
              <h3>Τελικός Νόμος</h3>
              {state.splitFinalStatus === 'loading' && <LoadingPanel message="Διαχωρισμός…" />}
              {state.splitFinalError && (
                <ErrorBanner
                  message={state.splitFinalError}
                  onRetry={() => {
                    void splitFinal()
                  }}
                />
              )}
              {state.splitFinalStatus === 'ready' &&
                (state.finalArticles.length === 0 ? (
                  <EmptyState message="Δεν βρέθηκαν άρθρα." />
                ) : (
                  <ArticlePreview articles={state.finalArticles} />
                ))}
            </div>
          </div>
        </div>

        {state.compareError && (
          <ErrorBanner message={state.compareError} onRetry={runCompareAndContinue} />
        )}
      </StepContainer>
    </>
  )
}

function ArticlePreview({ articles }: { articles: { article_number: string; title: string }[] }) {
  return (
    <div className="article-preview">
      <p className="article-preview__count">{articles.length} άρθρα βρέθηκαν</p>
      <ul className="article-preview__list article-preview__list--detailed">
        {articles.slice(0, 40).map((a) => (
          <li key={`${a.article_number}-${a.title}`} className="article-preview__item">
            <p className="article-preview__article">Άρθρο {a.article_number}</p>
            <p className="article-preview__title">
              <span>Title:</span> {a.title || 'Χωρίς τίτλο'}
            </p>
          </li>
        ))}
        {articles.length > 40 && (
          <li className="article-preview__more">…και {articles.length - 40} ακόμη</li>
        )}
      </ul>
    </div>
  )
}
