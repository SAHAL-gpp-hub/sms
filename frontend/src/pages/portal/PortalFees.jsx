// frontend/src/pages/portal/PortalFees.jsx
import { useState, useEffect, useCallback } from 'react'
import toast from 'react-hot-toast'
import { usePortalContext } from '../../layouts/portalContext'
import { extractPaymentError, feeAPI, paymentAPI, portalAPI } from '../../services/api'
import { PaymentOptions } from '../../components/fees/PaymentOptions'
import { SCHOOL_NAME } from '../../config'

const fmt = (n) =>
  new Intl.NumberFormat('en-IN', { style:'currency', currency:'INR', minimumFractionDigits:0 }).format(Number(n) || 0)

const fmtCheckout = (n) =>
  new Intl.NumberFormat('en-IN', { style:'currency', currency:'INR', minimumFractionDigits:2, maximumFractionDigits:2 }).format(Number(n) || 0)

const paymentBreakdown = (amount) => {
  const feeAmount = Math.round((Number(amount) || 0) * 100) / 100
  const platformCharge = Math.round(feeAmount * 2) / 100
  return {
    feeAmount,
    platformCharge,
    totalPayable: Math.round((feeAmount + platformCharge) * 100) / 100,
  }
}

let razorpayScriptPromise = null

const loadRazorpay = () => {
  if (window.Razorpay) return Promise.resolve(true)
  if (razorpayScriptPromise) return razorpayScriptPromise

  razorpayScriptPromise = new Promise((resolve, reject) => {
    document.querySelector('script[data-razorpay-checkout]')?.remove()
    const script = document.createElement('script')
    script.src = 'https://checkout.razorpay.com/v1/checkout.js'
    script.async = true
    script.dataset.razorpayCheckout = 'true'
    script.onload = () => resolve(true)
    script.onerror = () => {
      script.remove()
      razorpayScriptPromise = null
      reject(new Error('Failed to load Razorpay checkout'))
    }
    document.body.appendChild(script)
  })

  return razorpayScriptPromise
}

function FeeItem({ item }) {
  const balance = parseFloat(item.balance || 0)
  const paid    = parseFloat(item.paid_amount || 0)
  const total   = parseFloat(item.net_amount || 0)
  const paidPct = total > 0 ? Math.min((paid / total) * 100, 100) : 0
  const isPaid  = balance <= 0

  return (
    <div style={{ padding:'13px 0', borderBottom:'1px solid #f0f7f7' }}>
      <div style={{ display:'flex', alignItems:'flex-start', justifyContent:'space-between', gap:'10px', marginBottom:'8px' }}>
        <div>
          <div style={{ fontSize:'14px', fontWeight:700, color:'#0f172a' }}>{item.fee_head_name}</div>
          <div style={{ fontSize:'11.5px', color:'#64748b', marginTop:'2px', fontWeight:600 }}>
            {item.frequency} · {item.invoice_type === 'arrear' ? 'Arrear' : 'Current year'} · Billed: {fmt(total)}
          </div>
        </div>
        <div style={{ textAlign:'right', flexShrink:0 }}>
          {isPaid ? (
            <span style={{ fontSize:'12px', fontWeight:800, padding:'3px 10px', borderRadius:'20px', background:'#dcfce7', color:'#15803d', display:'inline-flex', alignItems:'center', gap:'3px' }}><svg width="10" height="10" fill="none" stroke="currentColor" viewBox="0 0 24 24" aria-hidden="true"><path strokeLinecap="round" strokeLinejoin="round" strokeWidth={2.5} d="M5 13l4 4L19 7"/></svg> Cleared</span>
          ) : (
            <div>
              <div style={{ fontSize:'15px', fontWeight:900, color:'#dc2626', letterSpacing:'-0.02em' }}>{fmt(balance)}</div>
              <div style={{ fontSize:'10px', fontWeight:700, color:'#dc2626' }}>due</div>
            </div>
          )}
        </div>
      </div>
      <div style={{ display:'flex', gap:'8px', alignItems:'center' }}>
        <div style={{ flex:1, height:'5px', background:'#f1f5f9', borderRadius:'3px', overflow:'hidden' }}>
          <div style={{ height:'100%', borderRadius:'3px', transition:'width 0.5s ease', width:`${paidPct}%`, background: isPaid ? '#16a34a':'#0d7377' }} />
        </div>
        <span style={{ fontSize:'10.5px', fontWeight:700, color: isPaid ? '#16a34a':'#0d7377', whiteSpace:'nowrap' }}>
          {fmt(paid)} paid
        </span>
      </div>
    </div>
  )
}

export default function PortalFees() {
  const { role, selectedChildId } = usePortalContext()
  const isParent = role === 'parent'

  const [ledger,  setLedger]  = useState(null)
  const [loading, setLoading] = useState(true)
  const [error,   setError]   = useState(false)
  const [payingOption, setPayingOption] = useState(false)
  const [pendingPayment, setPendingPayment] = useState(null)
  const [verifyingOrderId, setVerifyingOrderId] = useState('')
  const [paymentHistory, setPaymentHistory] = useState([])
  const [payOptions, setPayOptions] = useState(null)
  const [selectedOption, setSelectedOption] = useState(null)
  const [downloadingId, setDownloadingId] = useState(null)

  const handleDownloadReceipt = async (paymentId) => {
    if (!paymentId) {
      toast.error('Receipt unavailable for this transaction')
      return
    }
    try {
      setDownloadingId(paymentId)
      await feeAPI.downloadReceipt(paymentId)
    } catch (err) {
      console.error('Failed to download receipt PDF:', err)
      toast.error('Failed to download receipt PDF')
    } finally {
      setDownloadingId(null)
    }
  }

  const reloadLedger = useCallback(() => {
    setLoading(true); setError(false); setLedger(null)
    const req = isParent && selectedChildId
      ? portalAPI.getChildFees(selectedChildId)
      : !isParent
        ? portalAPI.getFees()
        : null

    if (!req) { setLoading(false); return }
    req.then(r => {
        setLedger(r.data)
        setLoading(false)
        // Fetch month-based payment options alongside the ledger so the portal
        // shows the exact same option cards as the admin panel.
        const studentId = r.data?.student_id || selectedChildId
        if (studentId) {
          feeAPI.getPaymentOptions(studentId)
            .then(res => { setPayOptions(res.data); setSelectedOption(null) })
            .catch(() => { setPayOptions(null); setSelectedOption(null) })
        } else {
          setPayOptions(null); setSelectedOption(null)
        }
      })
       .catch(() => { setError(true); setLoading(false) })
  }, [isParent, selectedChildId])

  useEffect(() => {
    reloadLedger()
  }, [reloadLedger])

  useEffect(() => {
    const studentId = ledger?.student_id || selectedChildId
    if (!studentId) return
    paymentAPI.history(studentId)
      .then(r => setPaymentHistory(r.data || []))
      .catch(() => setPaymentHistory([]))
  }, [ledger?.student_id, selectedChildId])

  const pollOrderStatus = async (orderId) => {
    setVerifyingOrderId(orderId)
    for (let attempt = 0; attempt < 8; attempt += 1) {
      const { data } = await paymentAPI.orderStatus(orderId)
      if (data.status === 'paid') {
        toast.success(`Payment confirmed · ${data.receipt_number || 'receipt generated'}`)
        reloadLedger()
        setVerifyingOrderId('')
        return data
      }
      if (data.status === 'failed' || data.status === 'expired') {
        setVerifyingOrderId('')
        throw new Error(data.failure_reason || `Payment ${data.status}`)
      }
      await new Promise(resolve => setTimeout(resolve, 1500))
    }
    setVerifyingOrderId('')
    toast('Payment is still pending. Check payment history before retrying.')
    return null
  }

  const handlePayNow = async (monthsToCover, amount) => {
    try {
      setPayingOption(true)
      await loadRazorpay()
      const { data: order } = await paymentAPI.createOrder({
        student_id: ledger.student_id || selectedChildId,
        amount,
        scope: 'current_year',
        months_to_cover: monthsToCover ?? null,
      })
      setPendingPayment(null)
      setVerifyingOrderId(order.order_id)

      const options = {
        key: order.key_id,
        amount: order.amount,
        currency: order.currency,
        name: SCHOOL_NAME,
        description: 'School fee payment',
        order_id: order.order_id,
        prefill: {
          name: order.student_name,
          contact: order.contact || '',
          email: order.email || '',
        },
        theme: { color: '#0d7377' },
        handler: async (response) => {
          try {
            await paymentAPI.verify({
              razorpay_order_id: response.razorpay_order_id,
              razorpay_payment_id: response.razorpay_payment_id,
              razorpay_signature: response.razorpay_signature,
            })
            await pollOrderStatus(response.razorpay_order_id)
          } catch (err) {
            toast.error(extractPaymentError(err).message)
          } finally {
            setPayingOption(false)
            setVerifyingOrderId('')
          }
        },
        modal: {
          ondismiss: () => {
            setPayingOption(false)
            setVerifyingOrderId('')
          },
        },
      }

      const checkout = new window.Razorpay(options)
      checkout.on('payment.failed', (response) => {
        toast.error(response.error?.description || 'Payment failed')
        setPayingOption(false)
      })
      checkout.open()
    } catch (err) {
      toast.error(extractPaymentError(err).message)
      setPayingOption(false)
    }
  }

  if (loading) return (
    <div>
      <style>{`@keyframes portalShimmer{0%{background-position:-200% center}100%{background-position:200% center}}`}</style>
      {[1,2,3].map(i => (
        <div key={i} style={{ height:'70px', borderRadius:'16px', background:'linear-gradient(90deg,#f0f7f7 25%,#e0eded 50%,#f0f7f7 75%)', backgroundSize:'200% auto', animation:'portalShimmer 1.5s linear infinite', marginBottom:'10px' }} />
      ))}
    </div>
  )

  if (error || !ledger) return (
    <div style={{ textAlign:'center', padding:'40px 20px', background:'white', borderRadius:'16px' }}>
      <div style={{ marginBottom:'10px', display:'flex', justifyContent:'center' }}><svg width="40" height="40" fill="none" stroke="#b45309" viewBox="0 0 24 24" aria-hidden="true"><path strokeLinecap="round" strokeLinejoin="round" strokeWidth={1.5} d="M12 9v4m0 4h.01M10.29 3.86L1.82 18a2 2 0 001.71 3h16.94a2 2 0 001.71-3L13.71 3.86a2 2 0 00-3.42 0z"/></svg></div>
      <div style={{ fontWeight:700, color:'#0f172a' }}>Couldn't load fee data</div>
      <div style={{ fontSize:'12.5px', color:'#64748b', marginTop:'4px' }}>
        {isParent && !selectedChildId ? 'Select a student first' : 'Please try again later'}
      </div>
    </div>
  )

  const totalDue     = parseFloat(ledger.total_due     || 0)
  const totalPaid    = parseFloat(ledger.total_paid    || 0)
  const totalBalance = parseFloat(ledger.total_balance || 0)
  const collPct      = totalDue > 0 ? Math.min((totalPaid / totalDue) * 100, 100) : 0
  const hasBalance   = totalBalance > 0
  const currentItems = (ledger.items || []).filter(item => item.invoice_type !== 'arrear')
  const arrearItems = (ledger.items || []).filter(item => item.invoice_type === 'arrear')
  const currentYearBalance = currentItems.reduce((sum, item) => sum + parseFloat(item.balance || 0), 0)
  const arrearBalance = arrearItems.reduce((sum, item) => sum + parseFloat(item.balance || 0), 0)
  const canPayOnline = ((isParent && Boolean(selectedChildId)) || role === 'student') && currentYearBalance > 0

  // Month-based payment options come from the backend (same endpoint as admin),
  // so the portal shows identical cards/logic as the admin panel.
  const options = payOptions?.summary?.options || []
  const pendingBreakdown = pendingPayment ? paymentBreakdown(pendingPayment.amount) : null

  const renderFeeSection = (title, items, empty, collapsed = false) => {
    const content = items.length === 0 ? (
      <div style={{ textAlign:'center', padding:'20px 0', color:'#94a3b8', fontSize:'13px' }}>{empty}</div>
    ) : (
      items.map((item, i) => <FeeItem key={`${title}-${item.student_fee_id || i}`} item={item} />)
    )
    if (collapsed) {
      return (
        <details style={{ background:'white', borderRadius:'16px', padding:'14px 16px', marginBottom:'12px', boxShadow:'0 1px 4px rgba(0,0,0,0.05)' }}>
          <summary style={{ fontSize:'10.5px', fontWeight:800, color:'#64748b', textTransform:'uppercase', letterSpacing:'0.08em', cursor:'pointer' }}>
            {title} · {items.length} item{items.length === 1 ? '' : 's'}
          </summary>
          <div style={{ marginTop:'8px' }}>{content}</div>
        </details>
      )
    }
    return (
    <div style={{ background:'white', borderRadius:'16px', padding:'14px 16px', marginBottom:'12px', boxShadow:'0 1px 4px rgba(0,0,0,0.05)' }}>
      <div style={{ fontSize:'10.5px', fontWeight:800, color:'#94a3b8', textTransform:'uppercase', letterSpacing:'0.08em', marginBottom:'2px' }}>
        {title} · {items.length} item{items.length === 1 ? '' : 's'}
      </div>
      {content}
    </div>
    )
  }

  return (
    <>
      <div style={{ marginBottom:'14px' }}>
        <h2 style={{ fontSize:'18px', fontWeight:900, color:'#0f172a', letterSpacing:'-0.02em' }}>Fee Statement</h2>
        <p style={{ fontSize:'12.5px', color:'#64748b', marginTop:'2px', fontWeight:600 }}>
          {ledger.student_name} · Academic year overview
        </p>
      </div>

      {/* Summary hero */}
      <div style={{
        background: hasBalance
          ? 'linear-gradient(135deg,#dc2626,#ef4444)'
          : 'linear-gradient(135deg,#0d7377,#14a085)',
        borderRadius:'18px', padding:'18px 20px', marginBottom:'12px',
        color:'white', position:'relative', overflow:'hidden',
      }}>
        <div style={{ position:'absolute', right:-20, top:-20, width:100, height:100, borderRadius:'50%', background:'rgba(255,255,255,0.08)' }} />
        <div style={{ position:'relative', zIndex:1 }}>
          <div style={{ fontSize:'11px', fontWeight:700, opacity:0.8, textTransform:'uppercase', letterSpacing:'0.1em', marginBottom:'6px' }}>
            {hasBalance ? 'Outstanding Balance' : 'All Fees Cleared'}
          </div>
          <div style={{ fontSize:'32px', fontWeight:900, letterSpacing:'-0.04em', lineHeight:1 }}>
            {fmt(totalBalance)}
          </div>
          <div style={{ display:'flex', gap:'16px', marginTop:'12px' }}>
            <div>
              <div style={{ fontSize:'10px', opacity:0.7, fontWeight:700 }}>TOTAL BILLED</div>
              <div style={{ fontSize:'14px', fontWeight:800 }}>{fmt(totalDue)}</div>
            </div>
            <div style={{ width:'1px', background:'rgba(255,255,255,0.3)' }} />
            <div>
              <div style={{ fontSize:'10px', opacity:0.7, fontWeight:700 }}>PAID SO FAR</div>
              <div style={{ fontSize:'14px', fontWeight:800 }}>{fmt(totalPaid)}</div>
            </div>
          </div>
          {/* Progress bar */}
          <div style={{ marginTop:'12px', height:'6px', background:'rgba(255,255,255,0.3)', borderRadius:'3px', overflow:'hidden' }}>
            <div style={{ height:'100%', borderRadius:'3px', width:`${collPct}%`, background:'white', transition:'width 0.6s ease' }} />
          </div>
          <div style={{ fontSize:'10.5px', opacity:0.8, marginTop:'4px', fontWeight:700 }}>
            {collPct.toFixed(0)}% collected
          </div>
        </div>
      </div>

      {/* Fee breakdown */}
      {verifyingOrderId && (
        <div style={{ background:'#eff6ff', border:'1px solid #bfdbfe', color:'#1d4ed8', borderRadius:'14px', padding:'12px 14px', marginBottom:'12px', fontSize:'13px', fontWeight:800 }}>
          Verifying payment status. Do not pay again until this finishes.
        </div>
      )}

      <div style={{ background:'white', borderRadius:'16px', padding:'14px 16px', marginBottom:'12px', boxShadow:'0 1px 4px rgba(0,0,0,0.05)' }}>
        <div style={{ fontSize:'10.5px', fontWeight:800, color:'#94a3b8', textTransform:'uppercase', letterSpacing:'0.08em', marginBottom:'8px' }}>
          Current Year Payment
        </div>
        <div style={{ display:'flex', justifyContent:'space-between', gap:'14px', alignItems:'center', marginBottom:'12px' }}>
          <div>
            <div style={{ fontSize:'13px', color:'#64748b', fontWeight:700 }}>Current-year outstanding</div>
            <div style={{ fontSize:'24px', color: currentYearBalance > 0 ? '#dc2626' : '#16a34a', fontWeight:900, letterSpacing:'-0.03em' }}>
              {fmt(currentYearBalance)}
            </div>
          </div>
          {arrearBalance > 0 && (
            <div style={{ textAlign:'right', flexShrink:0 }}>
              <div style={{ fontSize:'11px', color:'#92400e', fontWeight:800 }}>Arrears separate</div>
              <div style={{ fontSize:'13px', color:'#92400e', fontWeight:900 }}>{fmt(arrearBalance)}</div>
            </div>
          )}
        </div>
        {canPayOnline && options.length > 0 ? (
          <>
            <PaymentOptions
              options={options}
              selected={selectedOption}
              onSelect={(opt) => {
                setSelectedOption(opt)
                // Selecting a month card immediately surfaces the payment
                // breakdown (fee + 2% platform charge + total) so the parent
                // sees the full amount before paying. PaymentOptions hides its
                // own action button (hideAction), making the breakdown panel's
                // Pay button the single CTA.
                setPendingPayment({
                  months: opt.months,
                  label: opt.label,
                  amount: parseFloat(opt.amount),
                })
              }}
              actionLabel="Pay Now"
              onAction={() => {}}
              disabled={Boolean(payingOption) || Boolean(verifyingOrderId)}
              formatAmount={fmt}
              hideAction
            />

            {/* Payment confirmation breakdown — appears once a month option is
                chosen, before opening Razorpay. Shows fee + 2% platform charge.
                This is the single Pay CTA for the portal. */}
            {pendingPayment && pendingBreakdown && (
              <div style={{ marginTop:'12px', border:'1px solid #dbeafe', background:'#f8fbff', borderRadius:'14px', padding:'13px 14px' }}>
                <div style={{ display:'flex', alignItems:'center', justifyContent:'space-between', gap:'12px', marginBottom:'10px' }}>
                  <div style={{ fontSize:'13px', fontWeight:900, color:'#0f172a' }}>{pendingPayment.label}</div>
                  <button
                    type="button"
                    onClick={() => { setPendingPayment(null); setSelectedOption(null) }}
                    disabled={Boolean(payingOption)}
                    aria-label="Cancel payment"
                    style={{ border:0, background:'transparent', color:'#64748b', fontSize:'20px', lineHeight:1, cursor: payingOption ? 'wait' : 'pointer', padding:'0 2px' }}
                  >
                    ×
                  </button>
                </div>
                <div style={{ display:'grid', gap:'7px', fontSize:'13px', fontWeight:800, color:'#334155' }}>
                  <div style={{ display:'flex', justifyContent:'space-between', gap:'12px' }}>
                    <span>Fee Amount</span>
                    <span>{fmtCheckout(pendingBreakdown.feeAmount)}</span>
                  </div>
                  <div style={{ display:'flex', justifyContent:'space-between', gap:'12px' }}>
                    <span>Platform Charges (2%)</span>
                    <span>{fmtCheckout(pendingBreakdown.platformCharge)}</span>
                  </div>
                  <div style={{ borderTop:'1px solid #cbd5e1', marginTop:'2px', paddingTop:'8px', display:'flex', justifyContent:'space-between', gap:'12px', color:'#0f172a', fontSize:'14px' }}>
                    <span>Total Payable</span>
                    <span>{fmtCheckout(pendingBreakdown.totalPayable)}</span>
                  </div>
                </div>
                <button
                  type="button"
                  onClick={() => handlePayNow(pendingPayment.months, pendingPayment.amount)}
                  disabled={Boolean(payingOption) || Boolean(verifyingOrderId)}
                  style={{
                    width:'100%', marginTop:'12px', border:0, borderRadius:'12px', padding:'11px 12px',
                    background:'#0f172a', color:'white', fontWeight:900, cursor: payingOption || verifyingOrderId ? 'wait' : 'pointer',
                    opacity: payingOption || verifyingOrderId ? 0.7 : 1,
                  }}
                >
                  {payingOption ? 'Opening Razorpay…' : `Pay ${fmtCheckout(pendingBreakdown.totalPayable)}`}
                </button>
              </div>
            )}
          </>
        ) : canPayOnline && currentYearBalance > 0 ? (
          <div style={{ fontSize:'13px', color:'#64748b', fontWeight:700 }}>Loading payment options…</div>
        ) : (
          <div style={{ fontSize:'13px', color:'#64748b', fontWeight:700 }}>
            {currentYearBalance > 0
              ? 'Select a linked student to pay current-year fees online.'
              : 'Current-year fees are cleared.'}
          </div>
        )}
      </div>

      {renderFeeSection('Fee Breakdown', currentItems, 'No current-year fees assigned yet', true)}
      {renderFeeSection('Arrears From Previous Years', arrearItems, 'No previous-year arrears')}

      {paymentHistory.length > 0 && (
        <div style={{ background:'white', borderRadius:'16px', padding:'14px 16px', marginBottom:'12px', boxShadow:'0 1px 4px rgba(0,0,0,0.05)' }}>
          <div style={{ fontSize:'10.5px', fontWeight:800, color:'#94a3b8', textTransform:'uppercase', letterSpacing:'0.08em', marginBottom:'8px' }}>
            Payment History
          </div>
          {paymentHistory.map(order => (
            <div key={order.id} style={{ display:'flex', justifyContent:'space-between', alignItems:'center', gap:'10px', padding:'10px 0', borderTop:'1px solid #f1f5f9' }}>
              <div>
                <div style={{ fontSize:'13px', fontWeight:800, color:'#0f172a', display:'flex', alignItems:'center', gap:'8px', flexWrap:'wrap' }}>
                  <span>{fmt(order.gross_amount || order.amount)}</span>
                  {order.period_label && (
                    <span style={{ fontSize:'11px', background:'#e2e8f0', color:'#334155', padding:'2px 8px', borderRadius:'4px', fontWeight:600 }}>
                      {order.period_label}
                    </span>
                  )}
                </div>
                {order.platform_charge && Number(order.platform_charge) > 0 && (
                  <div style={{ fontSize:'11px', color:'#64748b', fontWeight:700, marginTop:'2px' }}>
                    Fee {fmt(order.net_amount)} · Platform Charges {fmt(order.platform_charge)}
                  </div>
                )}
                <div style={{ fontSize:'11.5px', color:'#64748b', marginTop:'2px' }}>
                  {order.receipt_number ? `Receipt: ${order.receipt_number}` : (order.razorpay_order_id || '—')}
                  {order.mode ? ` · Mode: ${order.mode}` : ''}
                </div>
              </div>
              <div style={{ display:'flex', alignItems:'center', gap:'8px', flexShrink:0 }}>
                <span style={{
                  fontSize:'11px',
                  fontWeight:900,
                  borderRadius:'999px',
                  padding:'4px 9px',
                  color: order.status === 'paid' ? '#15803d' : order.status === 'failed' ? '#b91c1c' : '#92400e',
                  background: order.status === 'paid' ? '#dcfce7' : order.status === 'failed' ? '#fee2e2' : '#fef3c7',
                }}>
                  {order.status}
                </span>
                {order.status === 'paid' && (
                  <button
                    type="button"
                    onClick={() => handleDownloadReceipt(order.payment_id)}
                    disabled={downloadingId === order.payment_id}
                    title="Download PDF Receipt"
                    style={{
                      border: '1px solid #cbd5e1',
                      background: 'white',
                      color: '#0f172a',
                      borderRadius: '8px',
                      padding: '5px 10px',
                      fontSize: '11.5px',
                      fontWeight: 700,
                      cursor: downloadingId === order.payment_id ? 'wait' : 'pointer',
                      display: 'inline-flex',
                      alignItems: 'center',
                      gap: '4px',
                    }}
                  >
                    <svg width="14" height="14" fill="none" stroke="currentColor" viewBox="0 0 24 24">
                      <path strokeLinecap="round" strokeLinejoin="round" strokeWidth={2} d="M4 16v1a3 3 0 003 3h10a3 3 0 003-3v-1m-4-4l-4 4m0 0l-4-4m4 4V4" />
                    </svg>
                    {downloadingId === order.payment_id ? 'Downloading…' : 'Receipt'}
                  </button>
                )}
              </div>
            </div>
          ))}
        </div>
      )}

      {hasBalance && !canPayOnline && (
        <div style={{ background:'#f8fafc', border:'1px solid #e2e8f0', borderRadius:'14px', padding:'13px 15px', display:'flex', alignItems:'flex-start', gap:'10px' }}>
          <svg width="18" height="18" fill="none" stroke="#64748b" viewBox="0 0 24 24" style={{flexShrink:0}} aria-hidden="true"><path strokeLinecap="round" strokeLinejoin="round" strokeWidth={1.8} d="M12 15v2m-6 4h12a2 2 0 002-2v-6a2 2 0 00-2-2H6a2 2 0 00-2 2v6a2 2 0 002 2zm10-10V7a4 4 0 00-8 0v4h8z"/></svg>
          <div>
            <div style={{ fontSize:'13px', fontWeight:700, color:'#334155' }}>Online payment is unavailable for this account right now</div>
            <div style={{ fontSize:'12px', color:'#64748b', marginTop:'3px', lineHeight:1.5 }}>
              Select a linked student, then pay outstanding fee items by UPI, card or net banking from this screen.
            </div>
          </div>
        </div>
      )}
    </>
  )
}