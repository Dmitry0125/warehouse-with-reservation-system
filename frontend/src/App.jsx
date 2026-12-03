import { useState, useEffect, useCallback, useRef } from 'react';
import { Package, FileText, BarChart3, ShoppingCart, CheckCircle, AlertTriangle, RefreshCw, Clock, User, Trash2, X } from 'lucide-react';
import {
  BarChart, Bar, XAxis, YAxis, Tooltip, ResponsiveContainer,
  PieChart, Pie, Cell, Legend
} from 'recharts';
import './App.css';


const API_URL = import.meta.env.VITE_API_URL || 'http://localhost:8000/api';
const COLORS = ['#2563eb', '#16a34a', '#eab308', '#dc2626', '#8b5cf6', '#06b6d4'];

const formatMoney = (value) =>
  Number(value || 0).toLocaleString('ru-RU', {
    minimumFractionDigits: 2,
    maximumFractionDigits: 2,
  });

const getErrorMessage = (data, fallback) => {
  if (!data) return fallback;
  if (Array.isArray(data.detail)) {
    return data.detail.map((item) => item.msg).join('; ');
  }
  return data.detail || fallback;
};

const CustomTopProductsTooltip = ({ active, payload }) => {
  if (active && payload && payload.length) {
    const data = payload[0].payload;
    return (
      <div style={{ background: '#fff', padding: '10px 14px', border: '1px solid #e2e8f0', borderRadius: 8, boxShadow: '0 4px 12px rgba(0,0,0,0.1)' }}>
        <p style={{ fontWeight: 600, marginBottom: 4 }}>{data.label}</p>
        <p style={{ fontSize: 13, color: '#2563eb' }}>Продано / в заказах: <strong>{data.value} шт.</strong></p>
        <p style={{ fontSize: 13, color: '#16a34a', marginTop: 2 }}>Итоговая выручка: <strong>{formatMoney(data.revenue)} ₽</strong></p>
      </div>
    );
  }
  return null;
};

export default function App() {
  const [activeTab, setActiveTab] = useState('warehouse');

  // Пользователи, справочники и текущий выбранный покупатель
  const [users, setUsers] = useState([]);
  const [selectedUserId, setSelectedUserId] = useState(1);
  const [categories, setCategories] = useState([]);
  const [zones, setZones] = useState([]);

  // Склад и фильтры
  const [products, setProducts] = useState([]);
  const [page, setPage] = useState(1);
  const [totalPages, setTotalPages] = useState(1);
  const [paidOrderId, setPaidOrderId] = useState(null);
  const [searchInput, setSearchInput] = useState('');
  const [search, setSearch] = useState('');
  const [categoryId, setCategoryId] = useState('');
  const [zoneName, setZoneName] = useState('');
  const [inStock, setInStock] = useState('');
  const productsRequestId = useRef(0);
  const searchTimeoutRef = useRef(null);

  // Корзина покупателя: массив объектов { product_id, name, price, quantity, maxStock }
  const [cart, setCart] = useState([]);
  const [hoveredProduct, setHoveredProduct] = useState(null);
  const [selectedProduct, setSelectedProduct] = useState(null);

  // Активный резерв и таймер
  const [lastOrder, setLastOrder] = useState(null);
  const [timeLeft, setTimeLeft] = useState(0);
  const [bannerState, setBannerState] = useState('hidden');
  const [notification, setNotification] = useState('');

  // Отчеты и графики
  const [threshold, setThreshold] = useState(10);
  const [deficitReport, setDeficitReport] = useState([]);
  const [reservationsReport, setReservationsReport] = useState([]);
  const [zonesReport, setZonesReport] = useState([]);
  const [ordersHistory, setOrdersHistory] = useState([]);
  const [chartCategories, setChartCategories] = useState([]);
  const [chartTopProducts, setChartTopProducts] = useState([]);
  const [chartPeriod, setChartPeriod] = useState('month'); // day, month, year
  const [chartStatuses, setChartStatuses] = useState([]);

  // Загружаем пользователей и справочники при старте
  useEffect(() => {
    fetch(`${API_URL}/users`)
      .then((res) => (res.ok ? res.json() : []))
      .then((data) => {
        setUsers(data);
        if (data.length > 0) setSelectedUserId(data[0].id);
      })
      .catch((error) => console.error('Не удалось загрузить пользователей', error));

    fetch(`${API_URL}/categories`)
      .then((res) => (res.ok ? res.json() : []))
      .then(setCategories)
      .catch((error) => console.error('Не удалось загрузить категории', error));

    fetch(`${API_URL}/zones`)
      .then((res) => (res.ok ? res.json() : []))
      .then(setZones)
      .catch((error) => console.error('Не удалось загрузить зоны склада', error));
  }, []);

  const fetchProducts = useCallback(async () => {
    const requestId = ++productsRequestId.current;
    const params = new URLSearchParams();
    if (search) params.append('search', search);
    if (categoryId) params.append('category_id', categoryId);
    if (zoneName) params.append('zone_name', zoneName);
    if (inStock !== '') params.append('in_stock', inStock);
    params.append('page', page);
    params.append('limit', 10);

    try {
      const res = await fetch(`${API_URL}/products?${params.toString()}`);
      if (!res.ok) throw new Error(`HTTP ${res.status}`);

      const data = await res.json();
      if (requestId !== productsRequestId.current) return;

      setProducts(data.items);
      setTotalPages(data.pages);
    } catch (error) {
      if (requestId === productsRequestId.current) {
        console.error('Не удалось загрузить товары', error);
        setNotification('Не удалось загрузить товары. Проверьте соединение с сервером.');
        setBannerState('expired');
      }
    }
  }, [search, categoryId, zoneName, inStock, page]);

  const fetchReports = useCallback(async () => {
    try {
      const [defRes, resvRes, zoneRes, histRes] = await Promise.all([
        fetch(`${API_URL}/reports/deficit?threshold=${threshold || 0}`),
        fetch(`${API_URL}/reports/reservations`),
        fetch(`${API_URL}/reports/zones`),
        fetch(`${API_URL}/orders/history`)
      ]);
      if (defRes.ok) setDeficitReport(await defRes.json());
      if (resvRes.ok) setReservationsReport(await resvRes.json());
      if (zoneRes.ok) setZonesReport(await zoneRes.json());
      if (histRes.ok) setOrdersHistory(await histRes.json());
    } catch (error) {
      console.error('Не удалось загрузить отчеты', error);
    }
  }, [threshold]);

  const fetchCharts = useCallback(async () => {
    try {
      const [catRes, topRes, statRes] = await Promise.all([
        fetch(`${API_URL}/charts/categories`),
        fetch(`${API_URL}/charts/top-products?period=${chartPeriod}`),
        fetch(`${API_URL}/charts/order-statuses`)
      ]);
      if (catRes.ok) setChartCategories(await catRes.json());
      if (topRes.ok) setChartTopProducts(await topRes.json());
      if (statRes.ok) setChartStatuses(await statRes.json());
    } catch (error) {
      console.error('Не удалось загрузить графики', error);
    }
  }, [chartPeriod]);

  const handleSearchChange = (value) => {
    setSearchInput(value);
    setPage(1);
    if (searchTimeoutRef.current) clearTimeout(searchTimeoutRef.current);
    searchTimeoutRef.current = setTimeout(() => setSearch(value.trim()), 300);
  };

  useEffect(() => () => {
    if (searchTimeoutRef.current) clearTimeout(searchTimeoutRef.current);
  }, []);


  useEffect(() => {
    if (activeTab === 'warehouse') fetchProducts();
    if (activeTab === 'reports') fetchReports();
    if (activeTab === 'charts') fetchCharts();
  }, [activeTab, fetchProducts, fetchReports, fetchCharts]);

  // Мгновенная синхронизация остатков только при возврате на вкладку
  useEffect(() => {
    const handleVisibilityChange = () => {
      if (!document.hidden) {
        if (activeTab === 'warehouse') fetchProducts();
        if (activeTab === 'reports') fetchReports();
      }
    };

    document.addEventListener('visibilitychange', handleVisibilityChange);
    return () => document.removeEventListener('visibilitychange', handleVisibilityChange);
  }, [activeTab, fetchProducts, fetchReports]);

  useEffect(() => {
    if (!lastOrder) return;

    const tick = () => {
      const remaining = Math.max(0, Math.ceil((lastOrder.deadline - Date.now()) / 1000));
      setTimeLeft(remaining);

      if (remaining <= 0) {
        setBannerState('expired');
        setNotification(`Время резерва по заказу #${lastOrder.id} истекло! Все товары возвращены на склад.`);
        setLastOrder(null);
        setTimeout(fetchProducts, 2500);
      } else if (remaining <= 4) {
        setBannerState('urgent');
      }
    };

    tick();
    const timer = setInterval(tick, 500);
    return () => clearInterval(timer);
  }, [lastOrder, fetchProducts]);

  // Добавление товара в корзину
  const addToCart = (product) => {
    setCart((prevCart) => {
      const existing = prevCart.find((item) => item.product_id === product.id);
      const maxStock = Number(product.total_stock);

      if (existing) {
        const currentMax = Math.min(existing.maxStock, maxStock);
        if (existing.quantity >= currentMax) return prevCart;
        return prevCart.map((item) =>
          item.product_id === product.id
            ? { ...item, quantity: item.quantity + 1, maxStock: currentMax }
            : item
        );
      }
      return [...prevCart, {
        product_id: product.id,
        name: product.name,
        price: Number(product.price),
        quantity: 1,
        maxStock
      }];
    });
  };

  const updateCartQty = (productId, delta) => {
    setCart((prev) =>
      prev
        .map((item) =>
          item.product_id === productId
            ? { ...item, quantity: Math.min(item.maxStock, Math.max(0, item.quantity + delta)) }
            : item
        )
        .filter((item) => item.quantity > 0)
    );
  };

  // Оформление единого заказа на всю корзину
  const handleCheckout = async () => {
    if (cart.length === 0) return;

    const payload = {
      user_id: Number(selectedUserId),
      items: cart.map((item) => ({
        product_id: item.product_id,
        quantity: item.quantity
      }))
    };

    try {
      const res = await fetch(`${API_URL}/orders`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify(payload)
      });

      const data = await res.json();
      if (!res.ok) {
        alert(getErrorMessage(data, 'Ошибка при резервировании заказа'));
        return;
      }

      const currentUser = users.find((u) => u.id === Number(selectedUserId))?.username || `ID ${selectedUserId}`;
      const seconds = Number(data.expires_in_seconds) || 10;
      setPaidOrderId(null); // Сбрасываем старый чек при оформлении нового заказа
      setLastOrder({ id: data.order_id, deadline: Date.now() + seconds * 1000 });
      setTimeLeft(seconds);
      setBannerState('active');
      setNotification(`Создан заказ #${data.order_id} (${currentUser}) на ${cart.length} поз. Товары зарезервированы!`);
      setCart([]);
      fetchProducts();
    } catch (error) {
      console.error('Ошибка оформления заказа', error);
      alert('Не удалось связаться с сервером');
    }
  };

  const handlePayOrder = async () => {
    if (!lastOrder) return;
    try {
      const res = await fetch(`${API_URL}/orders/${lastOrder.id}/pay`, { method: 'POST' });
      const data = await res.json();
      if (res.ok) {
        setBannerState('paid');
        setNotification(`Заказ #${lastOrder.id} успешно оплачен! Товар окончательно списан со склада.`);
        setPaidOrderId(lastOrder.id);
        setLastOrder(null);
        setTimeLeft(0);
        fetchProducts();
      } else {
        setBannerState('expired');
        setNotification(`Ошибка оплаты: ${getErrorMessage(data, 'неизвестная ошибка')}`);
        setLastOrder(null);
        setTimeLeft(0);
        setTimeout(fetchProducts, 2500);
      }
    } catch (error) {
      console.error('Ошибка оплаты', error);
      setNotification('Не удалось связаться с сервером');
    }
  };

  const handleCancelOrder = async () => {
    if (!lastOrder) return;
    try {
      const res = await fetch(`${API_URL}/orders/${lastOrder.id}/cancel`, { method: 'POST' });
      const data = await res.json();
      if (res.ok) {
        setBannerState('expired');
        setNotification(`Заказ #${lastOrder.id} отменён покупателем. Товары возвращены на склад.`);
        setLastOrder(null);
        setTimeLeft(0);
        fetchProducts();
      } else {
        setNotification(`Ошибка отмены: ${getErrorMessage(data, 'неизвестная ошибка')}`);
      }
    } catch (error) {
      console.error('Ошибка отмены', error);
      setNotification('Не удалось связаться с сервером');
    }
  };


  const totalCartSum = cart.reduce((sum, item) => sum + Number(item.price) * item.quantity, 0);

  return (
    <div className="container">
      <header>
        <h1><Package color="#2563eb" /> WMS: Склад и Резервирование</h1>
        
        <div style={{ display: 'flex', alignItems: 'center', gap: 16 }}>
          {/* Переключатель покупателя */}
          <div style={{ display: 'flex', alignItems: 'center', gap: 6, background: '#fff', padding: '6px 12px', borderRadius: 8, border: '1px solid #e2e8f0' }}>
            <User size={16} color="#2563eb" />
            <span style={{ fontSize: 13, color: '#64748b' }}>Покупатель:</span>
            <select
              value={selectedUserId}
              onChange={(e) => setSelectedUserId(Number(e.target.value))}
              style={{ border: 'none', padding: '2px 4px', fontWeight: 600, background: 'transparent' }}
            >
              {users.map((u) => (
                <option key={u.id} value={u.id}>
                  {u.username} (#{u.id})
                </option>
              ))}
            </select>
          </div>

          <div className="tabs">
            <button
              className={`tab-btn ${activeTab === 'warehouse' ? 'active' : ''}`}
              onClick={() => setActiveTab('warehouse')}
            >
              <ShoppingCart size={18} /> Склад и Корзина
            </button>
            <button
              className={`tab-btn ${activeTab === 'reports' ? 'active' : ''}`}
              onClick={() => setActiveTab('reports')}
            >
              <FileText size={18} /> Отчеты и Логи
            </button>
            <button
              className={`tab-btn ${activeTab === 'charts' ? 'active' : ''}`}
              onClick={() => setActiveTab('charts')}
            >
              <BarChart3 size={18} /> 3 Графика
            </button>
          </div>
        </div>
      </header>

      {/* ВКЛАДКА 1: СКЛАД, КОРЗИНА И РЕЗЕРВ */}
      {activeTab === 'warehouse' && (
        <>
          {bannerState !== 'hidden' && (
            <div className={`alert-banner ${bannerState === 'urgent' ? 'alert-urgent' : bannerState === 'expired' ? 'alert-expired' : ''}`}>
              <span>
                {notification}
                {lastOrder && (
                  <strong style={{ marginLeft: 8 }}>
                    <Clock size={14} style={{ verticalAlign: 'middle', marginRight: 4 }} />
                    {bannerState === 'urgent'
                      ? `Поторопитесь, бронь вот-вот сгорит! Осталось: ${timeLeft} сек.`
                      : `Осталось на оплату: ${timeLeft} сек.`}
                  </strong>
                )}
              </span>
              {lastOrder && (
                <div style={{ display: 'flex', gap: 8 }}>
                  <button className="btn btn-success" onClick={handlePayOrder}>
                    <CheckCircle size={14} style={{ marginRight: 6, verticalAlign: 'middle' }} />
                    Оплатить #{lastOrder.id}
                  </button>
                  <button className="btn btn-danger" onClick={handleCancelOrder}>
                    Отменить
                  </button>
                </div>
              )}
              {bannerState === 'paid' && paidOrderId && (
                <a
                  href={`${API_URL}/orders/${paidOrderId}/receipt`}
                  target="_blank"
                  rel="noreferrer"
                  className="btn btn-primary"
                  style={{ textDecoration: 'none' }}
                >
                  📄 Скачать PDF-чек (#{paidOrderId})
                </a>
              )}
            </div>
          )}

          {/* Блок текущей корзины (появляется, когда добавлен хотя бы 1 товар) */}
          {cart.length > 0 && (
            <div className="card" style={{ borderColor: '#93c5fd', background: '#f8fafc' }}>
              <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', marginBottom: 12 }}>
                <h3>🛒 Корзина текущего заказа (Покупатель #{selectedUserId})</h3>
                <button className="btn btn-primary" onClick={handleCheckout}>
                  Зарезервировать весь заказ ({formatMoney(totalCartSum)} ₽)
                </button>
              </div>
              <table>
                <thead>
                  <tr>
                    <th>Товар</th>
                    <th>Цена за шт.</th>
                    <th>Количество</th>
                    <th>Сумма</th>
                    <th></th>
                  </tr>
                </thead>
                <tbody>
                  {cart.map((item) => (
                    <tr key={item.product_id}>
                      <td><strong>{item.name}</strong></td>
                      <td>{formatMoney(item.price)} ₽</td>
                      <td>
                        <button className="btn" style={{ padding: '2px 8px', border: '1px solid #cbd5e1' }} onClick={() => updateCartQty(item.product_id, -1)}>-</button>
                        <strong style={{ margin: '0 10px' }}>{item.quantity} шт.</strong>
                        <button className="btn" style={{ padding: '2px 8px', border: '1px solid #cbd5e1' }} onClick={() => updateCartQty(item.product_id, 1)}>+</button>
                      </td>
                      <td>{formatMoney(Number(item.price) * item.quantity)} ₽</td>
                      <td>
                        <button className="btn" style={{ color: '#dc2626' }} onClick={() => updateCartQty(item.product_id, -item.quantity)}>
                          <Trash2 size={16} />
                        </button>
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}

          <div className="card">
            <div className="filters-bar">
              <input
                type="text"
                placeholder="Поиск по названию, SKU или ID..."
                value={searchInput}
                onChange={(e) => handleSearchChange(e.target.value)}
              />
              <select value={categoryId} onChange={(e) => { setCategoryId(e.target.value); setPage(1); }}>
                <option value="">Все категории</option>
                {categories.map((category) => (
                  <option key={category.id} value={category.id}>
                    {category.name}
                  </option>
                ))}
              </select>
              <select value={zoneName} onChange={(e) => { setZoneName(e.target.value); setPage(1); }}>
                <option value="">Все зоны склада</option>
                {zones.map((zone) => (
                  <option key={zone.id} value={zone.zone_name}>
                    Зона {zone.zone_name}{zone.description ? ` (${zone.description})` : ''}
                  </option>
                ))}
              </select>
              <select value={inStock} onChange={(e) => { setInStock(e.target.value); setPage(1); }}>
                <option value="">Любой остаток</option>
                <option value="true">Только в наличии (&gt; 0)</option>
                <option value="false">Нет на складе (0)</option>
              </select>
            </div>

            <table>
              <thead>
                <tr>
                  <th>ID</th>
                  <th>Артикул (SKU)</th>
                  <th>Наименование товара</th>
                  <th>Цена</th>
                  <th>Доступно к продаже</th>
                  <th>Действие</th>
                </tr>
              </thead>
              <tbody>
                {products.map((p) => (
                  <tr key={p.id}>
                    <td>#{p.id}</td>
                    <td><code>{p.sku}</code></td>
                    <td>
                      <div
                        className="product-cell-wrapper"
                        onMouseEnter={() => setHoveredProduct(p)}
                        onMouseLeave={() => setHoveredProduct(null)}
                      >
                        <strong
                          className="clickable-title"
                          onClick={() => {
                            setHoveredProduct(null);
                            setSelectedProduct(p);
                          }}
                        >
                          {p.name}
                        </strong>

                        {/* Компактное превью при наведении */}
                        {hoveredProduct?.id === p.id && (
                          <div className="hover-preview">
                            <img
                              src={p.image_url || '/images/no-photo.png'}
                              alt={p.name}
                              onError={(e) => { e.target.src = '/images/no-photo.png'; }}
                            />
                            <div style={{ fontSize: 12 }}>
                              <div style={{ fontWeight: 600, marginBottom: 4 }}>БЖУ на 100 г:</div>
                              <div style={{ color: '#475569' }}>
                                Б: {p.proteins ?? 0}г | Ж: {p.fats ?? 0}г | У: {p.carbs ?? 0}г
                              </div>
                              <div style={{ color: '#2563eb', fontSize: 11, marginTop: 4 }}>
                                Нажмите для подробностей →
                              </div>
                            </div>
                          </div>
                        )}
                      </div>
                    </td>
                    <td>{formatMoney(p.price)} ₽</td>
                    <td>
                      <span className={`badge ${p.total_stock >= 10 ? 'badge-green' : p.total_stock > 0 ? 'badge-yellow' : 'badge-red'}`}>
                        {p.total_stock} шт.
                      </span>
                    </td>
                    <td>
                      <button
                        className="btn btn-primary"
                        disabled={p.total_stock === 0}
                        onClick={() => addToCart(p)}
                      >
                        + В корзину
                      </button>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
            {/* Панель пагинации */}
            <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', marginTop: 16, paddingTop: 12, borderTop: '1px solid #e2e8f0' }}>
              <span style={{ fontSize: 13, color: '#64748b' }}>
                Страница <strong>{page}</strong> из <strong>{totalPages}</strong> (по 10 товаров)
              </span>
              <div style={{ display: 'flex', gap: 8 }}>
                <button
                  className="btn"
                  style={{ border: '1px solid #cbd5e1', background: '#fff' }}
                  disabled={page <= 1}
                  onClick={() => setPage((p) => p - 1)}
                >
                  ← Назад
                </button>
                <button
                  className="btn"
                  style={{ border: '1px solid #cbd5e1', background: '#fff' }}
                  disabled={page >= totalPages}
                  onClick={() => setPage((p) => p + 1)}
                >
                  Вперёд →
                </button>
              </div>
            </div>
          </div>
        </>
      )}

      {/* ВКЛАДКА 2: 3 ОТЧЕТА + ЖУРНАЛ ЗАКАЗОВ */}
      {activeTab === 'reports' && (
        <>
          <div className="card">
            <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center' }}>
              <h3>
                <AlertTriangle size={18} color="#dc2626" style={{ verticalAlign: 'middle' }} /> Отчет 1: Дефицит товаров
              </h3>
              <label style={{ fontSize: 14, display: 'flex', alignItems: 'center', gap: 8 }}>
                Критический порог (шт.):
                <input
                  type="number"
                  min="1"
                  max="100"
                  value={threshold}
                  onChange={(e) => setThreshold(Number(e.target.value))}
                  style={{ width: 80, padding: '6px 10px' }}
                />
              </label>
            </div>
            <table style={{ marginTop: 14 }}>
              <thead>
                <tr><th>ID</th><th>SKU</th><th>Товар</th><th>Доступно к продаже</th></tr>
              </thead>
              <tbody>
                {deficitReport.map((item) => (
                  <tr key={item.id}>
                    <td>#{item.id}</td>
                    <td>{item.sku}</td>
                    <td>{item.name}</td>
                    <td><span className="badge badge-red">{item.total_stock} шт.</span></td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>

          <div className="card">
            <h3>
              <RefreshCw size={18} color="#2563eb" style={{ verticalAlign: 'middle' }} /> Отчет 2: Активные резервы в корзинах прямо сейчас
            </h3>
            <table style={{ marginTop: 14 }}>
              <thead>
                <tr><th>Заказ</th><th>Покупатель</th><th>Товар</th><th>Забронировано</th><th>Сгорит (локальное время)</th></tr>
              </thead>
              <tbody>
                {reservationsReport.length === 0 ? (
                  <tr><td colSpan="5" style={{ textAlign: 'center', color: '#64748b' }}>Активных резервов сейчас нет</td></tr>
                ) : (
                  reservationsReport.map((r, i) => (
                    <tr key={i}>
                      <td>#{r.order_id}</td>
                      <td>{r.username}</td>
                      <td>{r.product_name}</td>
                      <td><strong>{r.total_reserved} шт.</strong></td>
                      <td>{new Date(r.expires_at).toLocaleTimeString()}</td>
                    </tr>
                  ))
                )}
              </tbody>
            </table>
          </div>

          <div className="card">
            <h3>Отчет 3: Загруженность ячеек адресного хранения по зонам</h3>
            <table style={{ marginTop: 14 }}>
              <thead>
                <tr><th>Зона</th><th>Всего ячеек</th><th>Занято</th><th>Свободно</th></tr>
              </thead>
              <tbody>
                {zonesReport.map((z) => (
                  <tr key={z.zone_name}>
                    <td><strong>Зона {z.zone_name}</strong></td>
                    <td>{z.total_cells}</td>
                    <td><span className="badge badge-yellow">{z.occupied_cells}</span></td>
                    <td><span className="badge badge-green">{z.free_cells}</span></td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>

          <div className="card">
            <h3>Журнал последних заказов (Лог операций)</h3>
            <table style={{ marginTop: 14 }}>
              <thead>
                <tr>
                  <th>№ Заказа</th>
                  <th>Покупатель</th>
                  <th>Кол-во товаров</th>
                  <th>Время создания</th>
                  <th>Статус</th>
                  <th>Чек</th>
                </tr>
              </thead>
              <tbody>
                {ordersHistory.map((ord) => (
                  <tr key={ord.id}>
                    <td><strong>#{ord.id}</strong></td>
                    <td>{ord.username}</td>
                    <td>{ord.items_count} шт.</td>
                    <td>{new Date(ord.created_at).toLocaleString()}</td>
                    <td>
                      <span className={`badge ${ord.status === 'paid' ? 'badge-green' : ord.status === 'pending_payment' ? 'badge-yellow' : 'badge-red'}`}>
                        {ord.status}
                      </span>
                    </td>
                    <td>
                      {ord.status === 'paid' ? (
                        <a
                          href={`${API_URL}/orders/${ord.id}/receipt`}
                          target="_blank"
                          rel="noreferrer"
                          style={{ color: '#2563eb', fontWeight: 500, textDecoration: 'none' }}
                        >
                          📄 Чек
                        </a>
                      ) : (
                        <span style={{ color: '#94a3b8', fontSize: 13 }}>—</span>
                      )}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </>
      )}

      {/* ВКЛАДКА 3: 3 ГРАФИКА */}
      {activeTab === 'charts' && (
        <div className="charts-grid">
          <div className="card">
            <h3>График 1: Доля категорий на складе (шт.)</h3>
            <div className="chart-box">
              <ResponsiveContainer>
                <PieChart>
                  <Pie data={chartCategories} dataKey="value" nameKey="label" cx="50%" cy="50%" outerRadius={90} label>
                    {chartCategories.map((_, idx) => (
                      <Cell key={idx} fill={COLORS[idx % COLORS.length]} />
                    ))}
                  </Pie>
                  <Tooltip />
                  <Legend />
                </PieChart>
              </ResponsiveContainer>
            </div>
          </div>

          <div className="card">
            <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', gap: 8 }}>
              <h3>График 2: Топ-5 товаров</h3>
              <select
                value={chartPeriod}
                onChange={(e) => setChartPeriod(e.target.value)}
                style={{ padding: '4px 8px', fontSize: 13 }}
              >
                <option value="day">За день</option>
                <option value="month">За месяц</option>
                <option value="year">За год</option>
              </select>
            </div>
            <div className="chart-box">
              <ResponsiveContainer>
                <BarChart data={chartTopProducts} layout="vertical" margin={{ left: 20 }}>
                  <XAxis type="number" />
                  <YAxis dataKey="label" type="category" width={120} tick={{ fontSize: 12 }} />
                  <Tooltip content={<CustomTopProductsTooltip />} />
                  <Bar dataKey="value" fill="#2563eb" radius={[0, 4, 4, 0]} />
                </BarChart>
              </ResponsiveContainer>
            </div>
          </div>

          <div className="card">
            <h3>График 3: Статистика заказов по статусам</h3>
            <div className="chart-box">
              <ResponsiveContainer>
                <BarChart data={chartStatuses}>
                  <XAxis dataKey="label" />
                  <YAxis />
                  <Tooltip />
                  <Bar dataKey="value" fill="#16a34a" radius={[4, 4, 0, 0]} />
                </BarChart>
              </ResponsiveContainer>
            </div>
          </div>
        </div>
      )}
      {/* МОДАЛЬНОЕ ОКНО КАРТОЧКИ ТОВАРА */}
      {selectedProduct && (
        <div className="modal-overlay" onClick={() => setSelectedProduct(null)}>
          <div className="modal-content" onClick={(e) => e.stopPropagation()}>
            <button className="modal-close" onClick={() => setSelectedProduct(null)}>
              <X size={18} />
            </button>

            <img
              src={selectedProduct.image_url || '/images/no-photo.png'}
              alt={selectedProduct.name}
              className="product-img"
              onError={(e) => {
                e.currentTarget.onerror = null; // Защита от бесконечного цикла, если no-photo.png тоже не найден
                e.currentTarget.src = '/images/no-photo.png';
              }}
            />

            <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'flex-start', gap: 12 }}>
              <div>
                <span style={{ fontSize: 12, color: '#64748b' }}>Артикул: {selectedProduct.sku}</span>
                <h2 style={{ fontSize: 20, marginTop: 2 }}>{selectedProduct.name}</h2>
              </div>
              <span style={{ fontSize: 20, fontWeight: 700, color: '#2563eb', whiteSpace: 'nowrap' }}>
                {formatMoney(selectedProduct.price)} ₽
              </span>
            </div>

            <p style={{ marginTop: 12, fontSize: 14, lineHeight: 1.5, color: '#475569' }}>
              {selectedProduct.description || 'Описание товара пока не добавлено.'}
            </p>

            {/* Сетка БЖУ на 100г */}
            <div style={{ marginTop: 16 }}>
              <span style={{ fontSize: 12, fontWeight: 600, color: '#64748b', textTransform: 'uppercase' }}>
                Пищевая ценность (на 100 г):
              </span>
              <div className="bju-grid">
                <div className="bju-box">
                  <span>Белки</span>
                  <strong>{selectedProduct.proteins ?? 0} г</strong>
                </div>
                <div className="bju-box">
                  <span>Жиры</span>
                  <strong>{selectedProduct.fats ?? 0} г</strong>
                </div>
                <div className="bju-box">
                  <span>Углеводы</span>
                  <strong>{selectedProduct.carbs ?? 0} г</strong>
                </div>
              </div>
            </div>

            <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', marginTop: 20, paddingTop: 16, borderTop: '1px solid #e2e8f0' }}>
              <span className={`badge ${selectedProduct.total_stock >= 10 ? 'badge-green' : selectedProduct.total_stock > 0 ? 'badge-yellow' : 'badge-red'}`}>
                Доступно: {selectedProduct.total_stock} шт.
              </span>

              <button
                className="btn btn-primary"
                disabled={selectedProduct.total_stock === 0}
                onClick={() => {
                  addToCart(selectedProduct);
                  setSelectedProduct(null);
                }}
              >
                + Добавить в корзину
              </button>
            </div>
          </div>
        </div>
      )}
    </div>
  );
}
